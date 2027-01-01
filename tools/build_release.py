"""Build a full LANMinecraft release from the verified CurseForge stage."""

import argparse
from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from multiplayer_warning import PATH, apply_default, verify_default, verify_release
from publish_translation import LOCK, checked_jar

PACK = Path(__file__).resolve().parents[1]
PRESET = "launcher/controls-preset.txt"


def build(launcher_source, stage, output, revision, translation):
    sys.path.insert(0, str(launcher_source / "tools/PackData/CurseForge"))
    import stage_release as shared
    from stage_release import prepare, release_overlay as overlay

    out = prepare.check_output(output, launcher_source)
    prepare.no_links(stage)
    if stage.parent != out.parent:
        raise ValueError("The verified stage and output must belong to the same owned run.")
    author = overlay.read_lock(PACK / overlay.COMPLETE_LOCK, "complete")
    client = overlay.read_lock(PACK / overlay.CLIENT_LOCK, "client-only")
    overlay.same_author(client, author)
    policy, excluded = overlay.verify_stage(stage, PACK, author)
    recipe, _, _, _ = overlay.source_policy(PACK, author)
    jar_patches = prepare.jar_metadata_patches(recipe, author, PACK)
    book_jars = prepare.book_jar_localizations(recipe, author, PACK, jar_patches)
    generated = shared.check_source(PACK, revision, "minecraft-15", policy, jar_patches, recipe, book_jars)
    pins, required = overlay.payload_inventory(author, policy, excluded, [*jar_patches, *book_jars])
    payload = {path: pins[path] for path in required}
    game = prepare.native_path(stage / "game")
    inventory = prepare.read_local_json(PACK / "library/loaded-mods.json")
    if not any(mod["id"] == "kubejs" and mod["source"] in payload for mod in inventory["mods"]):
        raise ValueError("The warning template requires the client-side KubeJS loader.")
    for relative in (PRESET, LOCK, "tools/build_release.py", "tools/multiplayer_warning.py"):
        if (PACK / relative).read_bytes() != shared.git(PACK, "show", f"{revision}:{relative}"):
            raise ValueError(f"Expected the committed contents of {relative}")
    lock = prepare.read_local_json(PACK / LOCK)
    jar, _ = checked_jar(lock, translation)
    original = game / PATH
    prepare.no_links(original)
    if PATH in pins:
        previous = original.read_bytes()
    elif original.exists():
        raise ValueError("The author stage contains an unlocked options template.")
    else:
        previous = b""
    warning = apply_default(previous)
    verify_default(warning)
    additions = {PRESET: (PACK / PRESET).read_bytes(), lock["path"]: jar}
    if any(path in pins or (game / path).exists() for path in additions):
        raise ValueError("An author file overlaps a maintained Liminal Industries addition.")

    with TemporaryDirectory(prefix=".liminal-release-", dir=out.parent) as temporary, ExitStack() as restore:
        for path, data in {PATH: warning, **additions}.items():
            target = game / prepare.safe_path(path)
            prepare.no_links(target)
            if target.exists():
                before = target.read_bytes()
                if before != data:
                    restore.callback(target.write_bytes, before)
                    target.write_bytes(data)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                restore.callback(target.unlink, missing_ok=True)
                with target.open("xb") as stream:
                    stream.write(data)
            payload[path] = prepare.fingerprint(data)
        pending = Path(temporary) / "release"
        library = shared.stage_library(game, pending, revision, metadata_root=PACK, shipped=payload)
        shared.verify_library(pending, library)
        with ZipFile(pending / "assets" / library["name"]) as archive:
            card = prepare.decode_json(archive.read("library.json"))
        files = [{"path": path, **payload[path]} for path in sorted(payload)]
        manifest = {
            "schemaVersion": 2, "packId": "minecraft-15", "revision": revision, "generatedAtUtc": generated,
            "minecraftVersion": author["pack"]["minecraftVersion"], "loader": author["pack"]["loader"],
            "modCount": sum(mod["isLoadedMod"] for mod in card["mods"] + card.get("technicalMods", [])),
            "requiredLauncherFeatures": [prepare.REQUIRED_SHARE_FEATURE],
            "files": files, "assets": shared.build_assets(game, pending / "assets", payload), "library": library,
        }
        verify_release(manifest, lambda asset: (pending / "assets" / asset["name"]).read_bytes())
        prepare.write_json(pending / "pack-manifest.json", manifest)
        pending.rename(out)
    return len(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher-source", type=Path, required=True)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--translation-jar", type=Path)
    args = parser.parse_args()
    try:
        count = build(args.launcher_source.resolve(), args.stage.absolute(), args.output,
                      args.revision, args.translation_jar)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Prepared and verified {count} files including {PATH}.")


if __name__ == "__main__":
    main()
