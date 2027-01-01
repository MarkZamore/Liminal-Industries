"""Publish the locked Original translation on top of the verified pack release."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tomllib
from urllib.request import Request, urlopen
from zipfile import ZipFile

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS / "keybinds"))
from publish_preset import (MANIFEST, RELEASE, REPO, api, asset_index, check_asset,
                            command, fetch, json_bytes, pack, pin, preview_publisher, publish, tagged_revision, unpack)

from multiplayer_warning import verify_release as verify_multiplayer_warning

LOCK = "tools/translation-lock.json"


def download(url, attempts=4):
    for attempt in range(attempts):
        try:
            request = Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "LANMinecraft-release-verification"})
            with urlopen(request, timeout=90) as response:
                return response.read()
        except OSError:
            if attempt + 1 == attempts:
                raise
            time.sleep(2 ** attempt)


def checked_jar(lock, local_jar):
    data = local_jar.read_bytes() if local_jar else download(lock["downloadUrl"])
    if pin(data) != {key: lock[key] for key in ("sizeBytes", "sha256")}:
        raise ValueError("Translation JAR differs from the one verified in Forge.")
    with ZipFile(BytesIO(data)) as jar:
        config = tomllib.loads(jar.read("META-INF/mods.toml").decode())
        profile = json.loads(jar.read("liminal_industries_ru/profiles.json"))["profiles"]["o"]
    if config["license"] != lock["license"] or profile["version"] != "1.19.3-original":
        raise ValueError("Wrong translation license or Original profile.")
    return data, config["mods"][0]


def plan(release, lock, revision, local_jar):
    assets = asset_index(release)
    current = assets[MANIFEST]
    baseline = json.loads(fetch({"name": MANIFEST, "sha256": current["digest"].removeprefix("sha256:"),
                                 "sizeBytes": current["size"]}, assets))
    old = lock["baselineRevision"]
    if baseline["revision"] != old or tagged_revision() != old or baseline["packId"] != "minecraft-15":
        raise ValueError("The baseline used for native QA has changed.")
    allowed = {LOCK, ".github/workflows/publish-translation.yml", "tools/publish_translation.py",
               "library/loaded-mods.json", "library/mod-pages.json", "README.md"}
    changed = set(command("git", "diff", "--name-only", old, revision).decode().splitlines())
    if changed - allowed or LOCK not in changed:
        raise ValueError(f"Unexpected source changes: {sorted(changed - allowed)}")
    for asset in (*baseline["assets"], baseline["library"]):
        check_asset(asset, assets[asset["name"]])
    verify_multiplayer_warning(baseline, lambda asset: fetch(asset, assets))
    jar, mod = checked_jar(lock, local_jar)
    path = lock["path"]
    identifier = mod["modId"]
    if identifier != lock["modId"] or not path == f"mods/{Path(path).name}" or any(f["path"] == path for f in baseline["files"]):
        raise ValueError("Unexpected translation identity or path.")
    definition = next(m for m in json.loads((ROOT / "library/loaded-mods.json").read_bytes())["mods"]
                      if m["id"] == identifier)
    if (definition["nativeSourceFile"], definition["source"], definition["name"], definition["version"]) != (
            Path(path).name, path, mod["displayName"], mod["version"]):
        raise ValueError("Authored mod inventory disagrees with the tested JAR.")
    page = json.loads((ROOT / "library/mod-pages.json").read_bytes())[identifier]
    if not lock["sourceUrl"].startswith(page.rstrip("/") + "/files/"):
        raise ValueError("Authored mod page disagrees with the verified CurseForge file.")

    library = baseline["library"]
    entries = unpack(fetch(library, assets), ("library.json", "preview.jpg"))
    card = json.loads(entries["library.json"])
    if card["revision"] != old or card["id"] != baseline["packId"] or any(m["id"] == identifier for m in card["mods"] + card.get("technicalMods", [])):
        raise ValueError("Wrong baseline library or translation already present.")
    card["mods"].append({"id": identifier, "name": definition["name"], "version": definition["version"],
                         "isLoadedMod": True, "isLibrary": False, "parentId": None,
                         "websiteUrl": page, "websiteAvailable": True})
    card["mods"].sort(key=lambda m: (m["name"].casefold(), m["id"]))
    card["revision"] = revision
    entries["library.json"] = json_bytes(card)
    library_data = pack(entries)
    library.update(name=f"library-{pin(library_data)['sha256']}.zip", revision=revision, **pin(library_data))
    mod_data = pack({path: jar})
    asset_name = f"r-{pin(mod_data)['sha256'][:12]}-mods.north-cat.zip"
    baseline["files"].append({"path": path, **pin(jar)})
    baseline["files"].sort(key=lambda f: f["path"])
    baseline["assets"].append({"name": asset_name, "kind": "zipRoot", "covers": [path], **pin(mod_data)})
    baseline["assets"].sort(key=lambda a: a["name"])
    if sorted(path for item in baseline["assets"] for path in item["covers"]) != sorted(f["path"] for f in baseline["files"]):
        raise ValueError("Release assets do not cover the file inventory exactly once.")
    baseline.update(revision=revision, modCount=sum(m["isLoadedMod"] for m in card["mods"] + card.get("technicalMods", [])),
                    generatedAtUtc=command("git", "show", "-s", "--format=%cI", revision).decode().strip())
    return {asset_name: mod_data, library["name"]: library_data, MANIFEST: json_bytes(baseline)}


def verify_public(lock, revision):
    base = f"https://github.com/{REPO}/releases/download/pack-latest/"
    def get(name):
        return download(f"{base}{name}?check={time.time_ns()}")

    # The newly published manifest may take a few seconds to reach the CDN.
    manifest = None
    for attempt in range(6):
        manifest = json.loads(get(MANIFEST))
        if manifest["revision"] == revision:
            break
        time.sleep(2 ** attempt)
    if manifest["revision"] != revision:
        raise ValueError("The public manifest is not from the expected revision.")
    verify_multiplayer_warning(manifest, lambda asset: get(asset["name"]))
    files = {f["path"]: {k: f[k] for k in ("sha256", "sizeBytes")} for f in manifest["files"]}
    if files[lock["path"]] != {k: lock[k] for k in ("sha256", "sizeBytes")}:
        raise ValueError("Public manifest differs from the tested translation.")

    def verify(asset):
        data = get(asset["name"])
        if pin(data) != {k: asset[k] for k in ("sha256", "sizeBytes")}:
            raise ValueError(f"Public asset hash/size differs: {asset['name']}")
        if asset["kind"] == "jar":
            if files[asset["covers"][0]] != pin(data):
                raise ValueError(f"Public file differs: {asset['name']}")
            return
        with ZipFile(BytesIO(data)) as archive:
            if sorted(archive.namelist()) != sorted(asset["covers"]):
                raise ValueError(f"Public archive members differ: {asset['name']}")
            for name in asset["covers"]:
                if files[name] != pin(archive.read(name)):
                    raise ValueError(f"Public archive member differs: {name}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(verify, manifest["assets"]))
    library = manifest["library"]
    data = get(library["name"])
    if pin(data) != {k: library[k] for k in ("sha256", "sizeBytes")}:
        raise ValueError("Public library hash/size differs.")
    card = json.loads(unpack(data, ("library.json", "preview.jpg"))["library.json"])
    if library["revision"] != revision or card["revision"] != revision or not any(
            mod["id"] == lock["modId"] and mod["isLoadedMod"] for mod in card["mods"]):
        raise ValueError("Public card is missing the translated mod.")
    print(f"Verified {len(files)} files in {len(manifest['assets'])} public assets, plus manifest and library.")


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument("--jar", type=Path)
    mode = arguments.add_mutually_exclusive_group()
    mode.add_argument("--stage-only", type=Path)
    mode.add_argument("--verify-public", action="store_true")
    args = arguments.parse_args()
    lock = json.loads((ROOT / LOCK).read_bytes())
    revision = command("git", "rev-parse", "HEAD").decode().strip()
    if args.verify_public:
        verify_public(lock, revision)
        return
    release = api(f"{RELEASE}/tags/pack-latest")
    contents = plan(release, lock, revision, args.jar)
    if args.stage_only:
        args.stage_only.mkdir()
        for name, data in contents.items():
            (args.stage_only / name).write_bytes(data)
        print(f"Staged translation for {revision}.")
        return
    sync = preview_publisher(REPO)
    digest = pin(contents[MANIFEST])["sha256"]
    with TemporaryDirectory() as directory:
        publish(release, lock["baselineRevision"], revision, contents, Path(directory))
    notes = "\n\nДобавлен клиентский русификатор North_Cat 0.2.0 для Original. Выберите русский язык в Minecraft.\n"
    notes += f"Источник: {lock['sourceUrl']} · Условия: {lock['licenseUrl']}\n"
    api(f"{RELEASE}/{release['id']}", "-X", "PATCH", "-f", "body=" + release["body"] + notes)
    sync(digest)


if __name__ == "__main__":
    main()
