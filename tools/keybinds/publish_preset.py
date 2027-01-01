"""Publish a launcher-only preset update using the existing verified pack assets."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from build_preset import PRESET, generate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from multiplayer_warning import verify_release as verify_multiplayer_warning

REPO = "MarkZamore/Liminal-Industries"
RELEASE = f"repos/{REPO}/releases"
REF = f"repos/{REPO}/git/ref/tags/pack-latest"
MANIFEST = "pack-manifest.json"
PRESET_PATH = "launcher/controls-preset.txt"
EPOCH = (1980, 1, 1, 0, 0, 0)


def command(*args):
    return subprocess.check_output(args)


def api(endpoint, *args):
    return json.loads(command("gh", "api", endpoint, *args))


def pin(data):
    return {"sha256": sha256(data).hexdigest(), "sizeBytes": len(data)}


def check_asset(record, metadata):
    if (metadata["digest"], metadata["size"]) != ("sha256:" + record["sha256"], record["sizeBytes"]):
        raise ValueError(f"GitHub asset pin mismatch: {record['name']}")


def fetch(record, assets):
    metadata = assets[record["name"]]
    check_asset(record, metadata)
    data = command("gh", "api", metadata["url"], "-H", "Accept: application/octet-stream")
    if pin(data) != {key: record[key] for key in ("sha256", "sizeBytes")}:
        raise ValueError(f"Downloaded asset pin mismatch: {record['name']}")
    return data


def unpack(data, names):
    with ZipFile(BytesIO(data)) as archive:
        if sorted(archive.namelist()) != sorted(names) or sum(i.file_size for i in archive.infolist()) > 2_000_000:
            raise ValueError("Unexpected members or size in a launcher/library asset.")
        return {name: archive.read(name) for name in names}


def pack(entries):
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(entries.items()):
            info = ZipInfo(name, EPOCH)
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
    return stream.getvalue()


def json_bytes(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


def stage(revision, assets):
    metadata = assets[MANIFEST]
    base = fetch({"name": MANIFEST, "sha256": metadata["digest"].removeprefix("sha256:"),
                  "sizeBytes": metadata["size"]}, assets)
    manifest = json.loads(base)
    old = manifest["revision"]
    if manifest["packId"] != "minecraft-15" or manifest["schemaVersion"] != 2:
        raise ValueError("Wrong baseline pack.")
    changes = command("git", "diff", "--name-only", old, revision).decode().splitlines()
    allowed = {".gitattributes", ".github/workflows/publish.yml", "README.md", "tools/qa-native-497.json", PRESET_PATH}
    allowed.update({".github/workflows/publish-translation.yml", "tools/publish_translation.py",
                    "tools/build_release.py", "tools/multiplayer_warning.py", "tools/test_multiplayer_warning.py"})
    inventory_path = "library/loaded-mods.json"
    if inventory_path in changes:
        inventory = json.loads(command("git", "show", f"{old}:{inventory_path}"))
        current = json.loads(command("git", "show", f"{revision}:{inventory_path}"))
        lock = json.loads(command("git", "show", f"{revision}:tools/translation-lock.json"))
        entry = {"path": lock["path"], "sha256": lock["sha256"], "sizeBytes": lock["sizeBytes"]}
        inventory["sourceJars"][lock["path"]] = lock["sha256"]
        if entry in manifest["files"] and current == inventory:
            allowed.add(inventory_path)
    if PRESET_PATH not in changes or any(p not in allowed and not p.startswith("tools/keybinds/") for p in changes):
        raise ValueError("The preset publisher requires a launcher-only preset change relative to pack-latest.")
    for asset in (*manifest["assets"], manifest["library"]):
        check_asset(asset, assets[asset["name"]])
    verify_multiplayer_warning(manifest, lambda asset: fetch(asset, assets))
    result = deepcopy(manifest)
    launcher = next(a for a in result["assets"] if "launcher/jvm-args.txt" in a["covers"])
    entries = unpack(fetch(launcher, assets), launcher["covers"])
    file_pins = {file["path"]: file for file in result["files"]}
    for name, data in entries.items():
        if file_pins[name] != {"path": name, **pin(data)}:
            raise ValueError(f"Launcher member mismatch: {name}")
    preset = PRESET.read_bytes()
    if preset != generate():
        raise ValueError("Commit the generated preset first.")
    entries[PRESET_PATH] = preset
    file_pins[PRESET_PATH] = {"path": PRESET_PATH, **pin(preset)}
    result["files"] = sorted(file_pins.values(), key=lambda entry: entry["path"])
    launcher_data = pack(entries)
    launcher.update(name=f"r-{pin(launcher_data)['sha256'][:12]}-launcher.zip",
                    covers=sorted(entries), **pin(launcher_data))
    result["assets"].sort(key=lambda a: a["name"])
    if sorted(path for asset in result["assets"] for path in asset["covers"]) != sorted(file_pins):
        raise ValueError("Release assets do not cover the file inventory exactly once.")
    library = result["library"]
    entries = unpack(fetch(library, assets), ("library.json", "preview.jpg"))
    card = json.loads(entries["library.json"])
    if library["revision"] != old or card["revision"] != old or card["id"] != "minecraft-15":
        raise ValueError("Wrong baseline library.")
    card["revision"] = revision
    entries["library.json"] = json_bytes(card)
    library_data = pack(entries)
    library.update(name=f"library-{pin(library_data)['sha256']}.zip", revision=revision, **pin(library_data))
    result.update(revision=revision,
                  generatedAtUtc=command("git", "show", "-s", "--format=%cI", revision).decode().strip())
    return old, {launcher["name"]: launcher_data, library["name"]: library_data, MANIFEST: json_bytes(result)}


def asset_index(release):
    pages = api(f"{RELEASE}/{release['id']}/assets?per_page=100", "--paginate", "--slurp")
    return {asset["name"]: asset for page in pages for asset in page}


def rename(asset, name):
    api(asset["url"], "-X", "PATCH", "-f", f"name={name}")


def tagged_revision():
    return api(REF)["object"]["sha"]


def publish(release, old, revision, content, temporary):
    assets = asset_index(release)
    old_manifest = assets[MANIFEST]
    manifest = content.pop(MANIFEST)
    pending = f"pack-manifest-{revision}.json"
    content[pending] = manifest
    for name, data in content.items():
        path = temporary / name
        path.write_bytes(data)
        if name not in assets:
            command("gh", "release", "upload", "pack-latest", str(path), "-R", REPO)
        assets = asset_index(release)
        fetch({"name": name, **pin(data)}, assets)

    if tagged_revision() != old or asset_index(release)[MANIFEST]["id"] != old_manifest["id"]:
        raise ValueError("pack-latest advanced during staging.")
    backup = f"pack-manifest-{old}.json"
    rename(old_manifest, backup)
    try:
        rename(assets[pending], MANIFEST)
        new_assets = asset_index(release)
        if fetch({"name": MANIFEST, **pin(manifest)}, new_assets) != manifest:
            raise ValueError("Updated manifest did not verify.")
        api(REF.replace("/git/ref/", "/git/refs/"), "-X", "PATCH", "-f", f"sha={revision}", "-F", "force=true")
    except Exception:
        if tagged_revision() == old:
            current = asset_index(release)
            if MANIFEST in current:
                rename(current[MANIFEST], pending)
            rename(old_manifest, MANIFEST)
        raise
    api(f"{RELEASE}/{release['id']}", "-X", "PATCH", "-f", f"target_commitish={revision}")


def preview_publisher(repository):
    """Check local prerequisites before upload. CI verifies the catalog in a separate job."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return lambda digest: None
    override = os.environ.get("LANMINECRAFT_ROOT")
    root = Path(override).resolve() if override else next(
        (p.parent for p in Path(__file__).resolve().parents if p.name == "LocalSources"), None)
    if root is None or not (root / "tools/catalog_previews.py").is_file():
        raise RuntimeError("Set LANMINECRAFT_ROOT to the launcher checkout containing tools/catalog_previews.py")

    def publish_preview(digest):
        subprocess.run([sys.executable, "-B", str(root / "tools/catalog_previews.py"),
                        "--publish", "--repo", repository.split("/")[-1],
                        "--expected-sha256", digest], cwd=root, check=True)

    return publish_preview


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage-only", type=Path)
    args = parser.parse_args()
    revision = command("git", "rev-parse", "HEAD").decode().strip()
    release = api(f"{RELEASE}/tags/pack-latest")
    old, content = stage(revision, asset_index(release))
    if tagged_revision() != old:
        raise ValueError("Tag and manifest baseline disagree.")
    if args.stage_only:
        args.stage_only.mkdir()
        for name, data in content.items():
            (args.stage_only / name).write_bytes(data)
    else:
        sync = preview_publisher(REPO)
        digest = pin(content[MANIFEST])["sha256"]
        with TemporaryDirectory() as directory:
            publish(release, old, revision, content, Path(directory))
        sync(digest)
    print(f"Preset {pin(PRESET.read_bytes())['sha256']} at {revision}.")


if __name__ == "__main__":
    main()
