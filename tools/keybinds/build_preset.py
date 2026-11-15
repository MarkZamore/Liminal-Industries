from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRESET = HERE.parents[1] / "launcher" / "controls-preset.txt"


def mappings(path):
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        name, key = line.split(":", 1)
        if not name.startswith("key_") or name in result:
            raise ValueError(f"Invalid or repeated binding: {line}")
        result[name] = key
    return result


def generate():
    registered = mappings(HERE / "registered-options.txt")
    overrides = json.loads((HERE / "overrides.json").read_bytes())
    if extras := overrides.keys() - registered.keys():
        raise ValueError(f"Unknown registered bindings: {sorted(extras)}")
    return "".join(f"{name}:{overrides.get(name, key)}\n" for name, key in registered.items()).encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        if PRESET.read_bytes() != generate():
            parser.exit(1, "The committed preset differs from its sources.\n")
    else:
        PRESET.write_bytes(generate())
