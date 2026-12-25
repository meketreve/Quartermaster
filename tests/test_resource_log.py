# pyright: basic

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from quartermaster.resource_log import (
    append_records,
    log_path,
    read_records,
    summarize_by_item,
)


def _ts(minutes: int = 0, seconds: int = 0) -> str:
    base = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    dt = base + timedelta(minutes=minutes, seconds=seconds)
    return dt.isoformat().replace("+00:00", "Z")


def test_append_creates_file(tmp_path: Path) -> None:
    home = tmp_path / "home"
    n = append_records(
        home,
        [
            {
                "ts": _ts(),
                "system": "Sol",
                "location": "Area18",
                "type_id": 123,
                "type_name": "Laranite",
                "group": "mineral",
                "distance_m": 1200.5,
                "source": "local_inventory",
            }
        ],
    )
    p = log_path(home)
    assert n == 1
    assert p.exists()
    rows = read_records(home)
    assert len(rows) == 1
    r = rows[0]
    assert r["type_name"] == "Laranite"
    assert r["type_id"] == 123
    assert r["location"] == "Area18"
    assert r["system"] == "Sol"
    assert r["source"] == "local_inventory"


def test_dedup_same_item_location_within_10min(tmp_path: Path) -> None:
    home = tmp_path / "home"
    recs = [
        {"ts": _ts(0), "type_name": "Laranite", "location": "Area18", "system": "Sol"},
        # duplicate by type_name (case-insensitive) + location within 10min window
        {
            "ts": _ts(5),
            "type_name": "laranite",
            "location": " area18 ",
            "system": " sol ",
        },
        # outside 10min window -> should be kept
        {"ts": _ts(11), "type_name": "Laranite", "location": "Area18", "system": "Sol"},
        # different location -> should be kept
        {
            "ts": _ts(1),
            "type_name": "Laranite",
            "location": "Lorville",
            "system": "Sol",
        },
    ]
    added = append_records(home, recs)
    rows = read_records(home, limit=100)
    # expected: first, 11min one, different location = 3
    assert added == 3
    assert len(rows) == 3
    locs = [(r.get("location"), r.get("ts")) for r in rows]
    assert ("Area18", _ts(0)) in locs
    assert ("Area18", _ts(11)) in locs
    assert ("Lorville", _ts(1)) in locs


def test_dedup_by_type_id_within_window(tmp_path: Path) -> None:
    home = tmp_path / "home"
    added = append_records(
        home,
        [
            {
                "ts": _ts(0),
                "type_id": 55,
                "type_name": "A",
                "location": "X",
                "system": "S",
            },
            {
                "ts": _ts(2),
                "type_id": 55,
                "type_name": "B-renamed",
                "location": "X",
                "system": "S",
            },
        ],
    )
    assert added == 1
    rows = read_records(home)
    assert len(rows) == 1
    assert rows[0]["type_id"] == 55


def test_cap_rotate_keeps_most_recent(tmp_path: Path) -> None:
    home = tmp_path / "home"
    # write more than 2000 distinct records
    total = 2050
    recs = []
    for i in range(total):
        recs.append(
            {
                "ts": _ts(
                    0, i
                ),  # same window irrelevant because location differs per item
                "type_name": f"Item-{i}",
                "type_id": i + 1,
                "location": f"Loc-{i}",
                "system": "Sys",
            }
        )
    added = append_records(home, recs)
    assert added == total
    rows = read_records(home, limit=5000)
    assert len(rows) == 2000
    # most recent are the last ones written
    names = [r.get("type_name") for r in rows]
    assert "Item-0" not in names
    assert "Item-49" not in names
    assert "Item-50" in names
    assert f"Item-{total - 1}" in names


def test_summarize_by_item_returns_last_per_item(tmp_path: Path) -> None:
    home = tmp_path / "home"
    append_records(
        home,
        [
            {
                "ts": _ts(0),
                "type_id": 1,
                "type_name": "Laranite",
                "location": "A",
                "system": "S",
            },
            {
                "ts": _ts(20),
                "type_id": 1,
                "type_name": "Laranite",
                "location": "B",
                "system": "S",
            },
            {
                "ts": _ts(5),
                "type_id": 2,
                "type_name": "Gold",
                "location": "C",
                "system": "S",
            },
        ],
    )
    rows = read_records(home, limit=100)
    summary = summarize_by_item(rows)
    by_id = {r.get("type_id"): r for r in summary}
    assert by_id[1]["location"] == "B"
    assert by_id[1]["ts"] == _ts(20)
    assert by_id[2]["location"] == "C"
    # newest first
    assert summary[0]["type_id"] == 1


def test_read_records_ignores_bad_lines(tmp_path: Path) -> None:
    home = tmp_path / "home"
    p = log_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    good = '{"ts":"2026-01-01T12:00:00Z","type_name":"Laranite","location":"A","source":"manual"}'
    p.write_text(
        "\n".join(
            [
                "{not json",
                "",
                "   ",
                good,
                "123",
                '"just a string"',
                "{broken",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rows = read_records(home, limit=100)
    assert len(rows) == 1
    assert rows[0]["type_name"] == "Laranite"
    assert rows[0]["location"] == "A"
