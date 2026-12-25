"""Bring what the player built up in Shipmind's add-ons. Nothing there changes."""

import json
import shutil
from pathlib import Path
from typing import cast

from .errors import SetupFailure
from .protocol import Row

FILES = (
    "atlas.json",
    "notes.json",
    "recipes-cache.json",
    "resource-log.jsonl",
    "sites.json",
    "tracked-recipes.json",
)
SETTINGS = "automation.json"
# Two programs doing the same work would fight over the ship.
SWITCHES = ("care", "refuel", "repair")


def other() -> Path:
    return Path.home() / ".shipmind"


def bring(home: Path, replace: bool = False) -> Row:
    from .host import held

    source = other()
    if held(home):
        raise SetupFailure("running", "Stop it first: quartermaster stop")
    if not source.is_dir():
        raise SetupFailure("nothing", "No Shipmind files on this computer.")
    home.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    kept: list[str] = []
    for name in (*FILES, SETTINGS):
        if not (source / name).is_file():
            continue
        if (home / name).exists() and not replace:
            kept.append(name)
            continue
        if name == SETTINGS:
            saved: object = json.loads((source / name).read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise SetupFailure("unreadable", "Shipmind's settings are unreadable.")
            settings = {**cast(Row, saved), **dict.fromkeys(SWITCHES, False)}
            (home / name).write_text(json.dumps(settings), encoding="utf-8")
        else:
            shutil.copyfile(source / name, home / name)
        copied.append(name)
    return {"copied": copied, "already here": kept, "switched off": list(SWITCHES)}
