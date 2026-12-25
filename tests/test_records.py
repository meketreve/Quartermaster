from __future__ import annotations

from pathlib import Path
from typing import Any

from quartermaster.records import (
    Logs,
    Sources,
    bill,
    match_name,
    parse_lines,
    summarize,
)


def _mined(time: str, units: int, ore: str) -> str:
    return (
        f"[ 2026.01.01 {time} ] (mining) <color=0x77ffffff>You mined "
        f"<font size=12><color=0xffaaaa00>{units}<color=0x77ffffff><font size=10>"
        f" units of <color=0xffffffff><font size=12>{ore}"
        "<color=0x77ffffff><font size=10>"
    )


def _hit(time: str, amount: int, side: str, name: str) -> str:
    return (
        f"[ 2026.01.01 {time} ] (combat) <color=0xff00ffff><b>{amount}</b> "
        f"<color=0x77ffffff><font size=10>{side}</font> "
        f"<b><color=0xffffffff>{name}</b><font size=10><color=0x77ffffff>"
        " - Test Laser - Hits"
    )


LOCAL = "\ufeff[ 2026.01.01 10:00:00 ] Keeper > Channel changed to Local : AAA|111"
LINES = [
    _mined("10:00:10", 40, "Test Ore"),
    _mined("10:01:10", 60, "Test Ore"),
    _hit("10:02:00", 25, "to", "Test Drone"),
    _hit("10:02:01", 7, "from", "Test Drone"),
    "[ 2026.01.01 10:02:02 ] (combat) Test Drone misses you completely",
    "[ 2026.01.01 10:02:03 ] (notify) Ship stopping",
    "[ 2026.01.01 10:02:04 ] Somebody > You mined nothing",
    LOCAL,
]


def test_summarizes_mining_combat_and_visits() -> None:
    events = sorted(parse_lines(LINES), key=lambda e: e.ts)
    summary = summarize(events)
    ore = summary["mining"]
    assert isinstance(ore, list)
    assert ore == [
        {
            "ore": "Test Ore",
            "units": 100.0,
            "cycles": 2,
            "systems": {"AAA|111": 100.0},
            "last": "2026-01-01T10:01:10Z",
        }
    ]
    assert summary["units_per_hour"] == 6000
    combat = summary["combat"]
    assert isinstance(combat, dict)
    assert (combat["dealt"], combat["received"], combat["misses_taken"]) == (25, 7, 1)
    assert summary["visits"] == [{"system": "AAA|111", "ts": "2026-01-01T10:00:00Z"}]
    assert summarize(events, "2026.01.02 00:00:00")["mining"] == []


def test_reads_both_log_encodings_and_missing_folder(tmp_path: Path) -> None:
    (tmp_path / "Gamelogs").mkdir()
    (tmp_path / "Chatlogs").mkdir()
    (tmp_path / "Gamelogs" / "1.txt").write_text(LINES[0], encoding="utf-8")
    (tmp_path / "Chatlogs" / "Local_1.txt").write_text(LOCAL[1:], encoding="utf-16")
    found, events = Logs(lambda: tmp_path).events()
    assert found
    assert [e.kind for e in events] == ["system", "mined"]
    assert Logs(lambda: None).events() == (False, [])


def _part(tid: int | None, name: str, per_run: float) -> dict[str, object]:
    return {"type_id": tid, "name": name, "per_run": per_run, "unit": "units"}


def test_bill_expands_missing_inputs_and_points_to_sources() -> None:
    recipes: list[dict[str, object]] = [
        {
            "recipe_id": 1,
            "name": "Widget",
            "kind": "print",
            "run_seconds": 10,
            "inputs_per_run": [
                _part(2, "Plate", 5),
                {
                    **_part(None, "Any item carrying: Test", 3),
                    "qualifying_types": [{"type_id": 9, "type_name": "Gel"}],
                },
            ],
            "outputs_per_run": [_part(1, "Widget", 1)],
        },
        {
            "recipe_id": 2,
            "name": "Test Ore",
            "kind": "refine",
            "inputs_per_run": [_part(3, "Test Ore", 1)],
            "outputs_per_run": [_part(2, "Plate", 4)],
        },
    ]
    cargo: list[dict[str, object]] = [
        {"type_id": 2, "quantity": 3},
        {"type_id": 9, "quantity": 100},
    ]
    sources = Sources(
        nearby=[{"type_name": "Test Ore", "distance": 500}],
        mined=[{"ore": "Test Ore", "systems": {"AAA|111": 9.0}, "last": "x"}],
        seen=[],
    )
    plan = bill("Widget", 2, recipes, cargo, sources)
    assert plan["missing"] == [{"name": "Test Ore", "unit": "units", "quantity": 2.0}]
    tree: Any = plan["tree"]
    plate, gel = tree["via"]["inputs"]
    assert (plate["need"], plate["have"], plate["via"]["runs"]) == (10, 3, 2)
    assert gel["missing"] == 0
    ore = plate["via"]["inputs"][0]
    assert ore["sources"]["nearby"][0]["distance"] == 500
    assert ore["sources"]["mined"][0]["system"] == "AAA|111"


def test_bill_ignores_recipes_that_loop() -> None:
    recipes: list[dict[str, object]] = [
        {
            "name": "Loop",
            "inputs_per_run": [_part(1, "A", 1)],
            "outputs_per_run": [_part(1, "A", 2)],
        }
    ]
    plan = bill("A", 1, recipes, [], Sources([], [], []))
    tree = plan["tree"]
    assert isinstance(tree, dict)
    assert "via" not in tree


def test_match_name() -> None:
    names = ["Plate", "Plate Press", "Gel"]
    assert match_name("plate", names) == ("Plate", [])
    assert match_name("ge", names) == ("Gel", [])
    assert match_name("pla", names) == (None, ["Plate", "Plate Press"])
    assert match_name("zzz", names) == (None, [])
