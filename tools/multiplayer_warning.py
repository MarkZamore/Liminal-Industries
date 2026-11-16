"""Preserve the Minecraft 1.20.1 multiplayer warning default in the pack."""

from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

PATH = "kubejs/config/defaultoptions.txt"
KEY = b"skipMultiplayerWarning"
LINE = KEY + b":true"


def is_warning_line(line):
    key, separator, _ = line.partition(b":")
    return separator and key.strip(b" \t") == KEY


def apply_default(source):
    """Set the flag while preserving all other setting lines byte for byte."""
    bom = b"\xef\xbb\xbf" if source.startswith(b"\xef\xbb\xbf") else b""
    source = source[len(bom):]
    if bom and (not source or is_warning_line(source.split(b"\n", 1)[0])):
        bom = b""
    lines = []
    found = False
    for line in source.splitlines(keepends=True):
        if not is_warning_line(line):
            lines.append(line)
        elif not found:
            lines.append(LINE + line[len(line.rstrip(b"\r\n")):])
            found = True
    if not found:
        newline = b"\r\n" if b"\r\n" in source else b"\n"
        if source and not source.endswith((b"\n", b"\r")):
            lines.append(newline)
        lines.append(LINE + newline)
    return bom + b"".join(lines)


def verify_default(data):
    lines = [line for line in data.removeprefix(b"\xef\xbb\xbf").splitlines() if is_warning_line(line)]
    # Minecraft expects the actual key with no surrounding whitespace.
    if lines != [LINE] or data.startswith(b"\xef\xbb\xbf" + LINE):
        raise ValueError(f"{PATH} must contain one active skipMultiplayerWarning:true")


def verify_release(manifest, read_asset):
    """Check the option in a ZIP whose bytes match the candidate manifest."""
    files = [row for row in manifest["files"] if row["path"] == PATH]
    assets = [row for row in manifest["assets"] if PATH in row["covers"]]
    if len(files) != 1 or len(assets) != 1 or assets[0]["kind"] != "zipRoot":
        raise ValueError(f"Expected one shipped {PATH}")
    asset = assets[0]
    raw = read_asset(asset)
    check_pin(raw, asset)
    with ZipFile(BytesIO(raw)) as archive:
        if archive.namelist().count(PATH) != 1:
            raise ValueError(f"Expected one {PATH} in {asset['name']}")
        data = archive.read(PATH)
    check_pin(data, files[0])
    verify_default(data)


def check_pin(data, pin):
    if len(data) != pin["sizeBytes"] or sha256(data).hexdigest() != pin["sha256"]:
        raise ValueError(f"Byte pin mismatch: {pin.get('path', pin.get('name'))}")
