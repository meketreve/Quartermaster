from __future__ import annotations

from pathlib import Path

import pytest

from quartermaster.notes import Notes


def test_persists_and_drops_empty_entries(tmp_path: Path) -> None:
    store = tmp_path / "notes.json"
    notes = Notes(store)
    notes.update({"id": 30, "name": "A01", "favorite": True})
    notes.update({"id": 30, "note": " ore here "})
    assert Notes(store).systems == {
        "30": {"name": "A01", "note": "ore here", "favorite": True}
    }
    notes.update({"id": 30, "favorite": False, "note": ""})
    assert Notes(store).systems == {}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"id": "30"},
        {"id": 30, "note": 1},
        {"id": 30, "note": "x" * 2001},
        {"id": 30, "favorite": "yes"},
        {"id": 30, "other": 1},
    ],
)
def test_rejects_bad_updates(tmp_path: Path, body: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Notes(tmp_path / "notes.json").update(body)


def test_never_overwrites_an_unreadable_file(tmp_path: Path) -> None:
    store = tmp_path / "notes.json"
    store.write_text("{broken", encoding="utf-8")
    notes = Notes(store)
    with pytest.raises(OSError):
        notes.update({"id": 30, "favorite": True})
    assert notes.status() == {"notes": {}, "broken": True}
    assert store.read_text(encoding="utf-8") == "{broken"
