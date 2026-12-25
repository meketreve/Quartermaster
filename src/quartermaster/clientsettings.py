"""Read and change settings saved by the game client (.dat, blue.marshal).

The format was worked out from real profiles. A setting is
``2c 2f 08 <FILETIME uint64 LE> <typed value>`` and its name is the string that
follows it. Only one-byte integers (tag 06) are rewritten, in place, after a
backup, and never while the game runs: the client would overwrite the file.
"""

from __future__ import annotations

import argparse
import datetime
import os
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from .errors import SetupFailure

GAME_PROCESS = "exefile.exe"
MARKER = b"\x2c\x2f\x08"
CONSTANTS = {
    0x1F: "true",
    0x20: "false",
    0x09: "true/1",
    0x08: "false/0",
    **{tag: f"<const {tag:#04x}>" for tag in (0x01, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F)},
}
INTEGER = 0x06


class Setting(NamedTuple):
    name: str
    value: str
    tag: int
    payload: int  # offset of the value's bytes
    filetime: int
    offset: int


def _length(data: bytes, at: int) -> tuple[int, int]:
    """String length at ``at`` and where its text starts."""
    size, start = data[at], at + 1
    if size & 0x80:
        size, start = (size & 0x7F) | (data[start] << 7), start + 1
    return size, start


def _value(data: bytes, at: int) -> tuple[str, int]:
    """Description and end offset of the typed value at ``at``."""
    tag, body = data[at], at + 1
    if tag in CONSTANTS:
        return CONSTANTS[tag], body
    if tag == INTEGER:
        return str(data[body]), body + 1
    if tag == 0x04:
        return str(struct.unpack_from("<i", data, body)[0]), body + 4
    if tag == 0x05:
        return str(struct.unpack_from("<H", data, body)[0]), body + 2
    if tag == 0x0A:
        return str(struct.unpack_from("<d", data, body)[0]), body + 8
    if tag == 0x12:
        size, start = _length(data, body)
        return repr(data[start : start + size].decode("utf-8", "replace")), start + size
    if tag == 0x29:
        return repr(chr(data[body])), body + 1
    if tag == 0x2F:
        size = data[body]
        raw = data[body + 1 : body + 1 + size]
        return str(int.from_bytes(raw, "little", signed=True)), body + 1 + size
    if tag in (0x14, 0x15):
        items: list[str] = []
        end = body + 1
        for _ in range(data[body]):
            item, end = _value(data, end)
            items.append(item)
        return "[" + ", ".join(items) + "]", end
    if tag in (0x24, 0x26):  # empty tuple and list
        return "[]", body
    if tag in (0x25, 0x27):  # one item
        item, end = _value(data, body)
        return f"[{item}]", end
    if tag == 0x2C and data[body : body + 2] == MARKER[1:]:
        return _value(data, body + 10)
    if tag == 0x2C:  # a pair
        first, end = _value(data, body)
        second, end = _value(data, end)
        return f"[{first}, {second}]", end
    raise ValueError(f"unknown tag {tag:#04x}")


def _setting_before(data: bytes, name: str, key: int) -> Setting | None:
    """The setting whose value ends exactly where the name starts."""
    at = key
    while (at := data.rfind(MARKER, max(4, key - 2048), at)) >= 0:
        try:
            filetime = struct.unpack_from("<Q", data, at + 3)[0]
            value, end = _value(data, at + 11)
        except (ValueError, IndexError, struct.error, RecursionError):
            continue
        if end == key:
            return Setting(name, value, data[at + 11], at + 12, filetime, at)
    return None


def settings(data: bytes) -> Iterator[Setting]:
    seen: set[int] = set()
    at = 5  # past the header
    while (at := data.find(b"\x12", at)) >= 0:
        try:
            size, start = _length(data, at + 1)
        except IndexError:
            return
        name = data[start : start + size]
        if not size or len(name) != size or not all(32 <= c < 127 for c in name):
            at += 1
            continue
        found = _setting_before(data, name.decode("ascii"), at)
        if found and found.offset not in seen:
            seen.add(found.offset)
            yield found
        at = start + size


def saved_at(filetime: int) -> str | None:
    if not filetime:
        return None
    try:
        return datetime.datetime.fromtimestamp(
            filetime / 10_000_000 - 11_644_473_600
        ).isoformat(sep=" ", timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def resolve(file: str, root: Path | None = None) -> Path:
    """A path, or the name of a file in the client's settings folders."""
    if (path := Path(file)).is_file():
        return path
    if root is None:
        root = Path(os.environ.get("LOCALAPPDATA", "")) / "CCP" / "EVE"
    found = sorted(root.glob(f"*eve_frontier*/settings_*/{file}"))
    if len(found) == 1:
        return found[0]
    if found:
        raise SetupFailure(
            "settings_ambiguous",
            "Pass the full path: " + ", ".join(map(str, found)),
        )
    known = sorted({p.name for p in root.glob("*eve_frontier*/settings_*/*.dat")})
    raise SetupFailure(
        "settings_missing",
        f"No settings file {file}. Found: {', '.join(known) or 'none'}",
    )


def game_running() -> bool:
    if sys.platform != "win32":
        raise SetupFailure(
            "unsupported", "Writing client settings needs Windows. Use --dry-run."
        )
    listed = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {GAME_PROCESS}", "/FO", "CSV", "/NH"],
        capture_output=True,
        check=False,
    )
    if listed.returncode:
        raise SetupFailure("process_list", "Could not check whether the game runs.")
    return GAME_PROCESS.encode() in listed.stdout.lower()


def list_settings(path: Path, filter_text: str = "") -> list[dict[str, str | None]]:
    return [
        {"name": s.name, "value": s.value, "saved_at": saved_at(s.filetime)}
        for s in settings(path.read_bytes())
        if filter_text.lower() in s.name.lower()
    ]


def set_int(
    path: Path,
    name: str,
    value: int,
    dry_run: bool = False,
    running: Callable[[], bool] = game_running,
) -> dict[str, Any]:
    """Rewrite one saved one-byte integer and keep a timestamped backup."""
    if not 0 <= value <= 255:
        raise SetupFailure("bad_value", "The value must be between 0 and 255.")
    if not dry_run and running():
        raise SetupFailure("game_running", "Close the game before changing settings.")
    data = bytearray(path.read_bytes())
    matches = [s for s in settings(bytes(data)) if s.name == name]
    if not matches:
        raise SetupFailure(
            "unknown_setting", f"{name} is not saved in this file. Nothing changed."
        )
    if len(matches) > 1:
        raise SetupFailure(
            "ambiguous_setting", f"{name} appears more than once. Nothing changed."
        )
    found = matches[0]
    if found.tag != INTEGER:
        raise SetupFailure(
            "not_an_integer", f"{name} is not a one-byte integer. Nothing changed."
        )
    result: dict[str, Any] = {
        "name": name,
        "old": data[found.payload],
        "new": value,
        "written": False,
    }
    if dry_run:
        return result
    stamp = f"{datetime.datetime.now():%Y%m%d-%H%M%S-%f}"
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, backup)
    data[found.payload] = value
    temporary = path.with_name(f"{path.name}.tmp-{stamp}")
    temporary.write_bytes(data)
    os.replace(temporary, path)
    return result | {"written": True, "backup": str(backup)}


def add_parser(commands: Any) -> None:
    parser = commands.add_parser(
        "settings",
        description="List or change settings saved by the game client. FILE is a path or a name such as core_user_<id>.dat.",
        epilog="Example: quartermaster settings list core_user_123.dat --filter camera",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", description="List saved settings.")
    listing.add_argument("file")
    listing.add_argument("--filter", default="", help="only names containing this")
    change = actions.add_parser(
        "set",
        description="Change a saved one-byte integer, after a backup. Refused while the game runs.",
    )
    change.add_argument("file")
    change.add_argument("key")
    change.add_argument("value", type=int)
    change.add_argument(
        "--dry-run", action="store_true", help="show the change without writing"
    )


def command(args: argparse.Namespace) -> dict[str, Any]:
    path = resolve(args.file)
    if args.action == "list":
        return {"file": str(path), "settings": list_settings(path, args.filter)}
    return {"file": str(path)} | set_int(path, args.key, args.value, args.dry_run)
