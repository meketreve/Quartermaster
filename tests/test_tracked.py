"""Schemas tracked in the game, checked against shapes the live game answered."""

from __future__ import annotations

import asyncio
import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest

from quartermaster.automation import recount
from quartermaster.gateway import Gateway
from quartermaster.industry_plan import countable
from quartermaster.protocol import Row
from quartermaster.tracked import Tracked, describe, mark_picks, tracked_ids

GIRDER, PLATE, SECTION = 99446, 98214, 99409
NICKEL, SILICA, PYROXENE = 96710, 96713, 97996


def saved(name: str, value: bytes) -> bytes:
    head = b"\x2c\x2f\x08" + struct.pack("<Q", 134_000_000_000_000_000)
    return head + value + b"\x12" + bytes([len(name)]) + name.encode()


def profile(recipes: bytes, blueprints: bytes = b"\x24") -> bytes:
    return (
        b"\x7e\x05\x00\x00\x00\x16\x02"
        + saved("tracked_blueprint_ids", blueprints)
        + saved("tracked_recipe_ids", recipes)
    )


def recipe(
    ident: int,
    name: str,
    makes: tuple[int, float],
    needs: list[Row],
    kind: str = "print",
) -> Row:
    out: Row = {"type_id": makes[0], "name": name, "per_run": makes[1]}
    return {
        "recipe_id": ident,
        "name": f"Assembler - {name}",
        "kind": kind,
        "run_seconds": 5.0,
        "max_runs": 1000,
        "inputs_per_run": needs,
        "outputs_per_run": [out],
        "facility": "Emergency Printer",
    }


def exact(kind: int, name: str, amount: float) -> Row:
    return {"type_id": kind, "name": name, "per_run": amount, "unit": "units"}


def carrying(trait: str, amount: float, *kinds: int) -> Row:
    return {
        "type_id": None,
        "name": f"Any item carrying: {trait}",
        "per_run": amount,
        "unit": "kg",
        "qualifying_types": [{"type_id": k} for k in kinds],
    }


RECIPES = [
    recipe(
        332,
        "Exclave Utility Section",
        (SECTION, 1.0),
        [
            exact(GIRDER, "Girder", 1041),
            exact(PLATE, "Structural Plate", 2886),
            carrying("Solid", 5736.7, NICKEL, SILICA),
        ],
    ),
    recipe(301, "Girder", (GIRDER, 3.0), [carrying("Structural", 1354.5, NICKEL)]),
    recipe(69, "Structural Plate", (PLATE, 150.0), [carrying("Metal", 1806.0, NICKEL)]),
]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (b"\x24", []),
        (b"\x25\x05\x4c\x01", [332]),  # as read from the live client
        (b"\x2c\x05\x4c\x01\x06\x45", [332, 69]),
        (b"\x14\x03\x05\x4c\x01\x06\x45\x05\x2d\x01", [332, 69, 301]),
        (b"\x14\x3c" + b"\x05\x4c\x01" * 60, [332] * 60),
    ],
)
def test_reads_every_shape_of_the_mark(value: bytes, expected: list[int]) -> None:
    assert tracked_ids(profile(value))["recipes"] == expected


def test_reads_blueprints_with_wide_ids() -> None:
    data = profile(b"\x24", b"\x25\x04" + struct.pack("<i", 99409))
    assert tracked_ids(data) == {"recipes": [], "blueprints": [99409]}


def test_a_schema_can_be_made_through_its_inputs() -> None:
    stock = {NICKEL: 2_036_059.0, PLATE: 782.0}
    found = describe(332, 1, RECIPES, stock)
    assert found["state"] == "chain"
    assert [(s["name"], s["runs"]) for s in found["steps"]] == [
        ("Girder", 347),
        ("Structural Plate", 15),
        ("Exclave Utility Section", 1),
    ]
    assert [i["state"] for i in found["inputs"]] == ["make", "make", "have"]
    assert stock == {NICKEL: 2_036_059.0, PLATE: 782.0}


def test_material_is_not_promised_twice() -> None:
    # Enough for the Girders alone, and for the Plates alone.
    found = describe(332, 1, RECIPES, {NICKEL: 347 * 1354.5 + 5736.7 + 10})
    assert found["state"] == "missing"
    assert found["steps"] == []
    [short] = found["missing"]
    assert short["name"] == "Any item carrying: Metal"
    assert short["short"] == pytest.approx(20 * 1806.0 - 10, abs=1)


def test_ready_when_everything_is_on_board() -> None:
    stock = {GIRDER: 1041.0, PLATE: 2886.0, SILICA: 6000.0}
    assert describe(332, 1, RECIPES, stock)["state"] == "now"
    assert describe(332, 2, RECIPES, stock)["state"] == "missing"
    assert describe(7, 1, RECIPES, stock) == {"recipe_id": 7, "state": "unknown"}


def test_only_the_largest_stacks_count() -> None:
    small: list[Row] = [{"type_id": 1, "quantity": 3}] * 73
    assert countable(small) == {1: 192.0}
    assert countable([*small, {"type_id": 1, "quantity": 29}]) == {1: 29 + 63 * 3}


def test_keeps_to_the_material_the_game_counted() -> None:
    entry = {**carrying("Light", 100, PYROXENE, SILICA), "you_have": 500.0}
    lens = recipe(5, "Lens", (9, 1.0), [entry])
    before: dict[int, float] = {PYROXENE: 9000.0, SILICA: 500.0}
    after: dict[object, float] = {PYROXENE: 9000.0, SILICA: 250.0}
    assert recount(lens, {**before}, after)["runs_covered"] == 2
    mark_picks([lens], before)
    assert describe(5, 1, [lens], before)["inputs"][0]["have"] == 500.0
    # Not enough of it: another material that qualifies is taken instead.
    assert describe(5, 6, [lens], before)["inputs"][0]["have"] == 9000.0


@dataclass
class Player:
    character_id: str = "42"


class Service:
    player = Player()

    def __init__(self) -> None:
        self.reads: list[object] = []

    async def read_commands_scoped(
        self, calls: list[tuple[str, Row]], scope: str
    ) -> Row:
        self.reads.append(calls[0][1]["module_id"])
        reply = {"ok": True, "result": {"recipes": RECIPES}}
        return {"available": True, "commands": {"list_recipes": reply}}


def test_reads_recipes_once_and_follows_the_file(tmp_path: Path) -> None:
    folder = tmp_path / "c_ccp_eve_frontier_x" / "settings_Default"
    folder.mkdir(parents=True)
    marks = folder / "core_char_42.dat"
    marks.write_bytes(profile(b"\x25\x05\x4c\x01"))
    store = tmp_path / "recipes.json"

    async def industry() -> Row:
        module = {"module_id": 8, "name": "Emergency Printer", "online": True}
        items = [{"type_id": NICKEL, "quantity": 2_000_000.0}]
        return {
            "commands": {
                "list_industry": {"ok": True, "result": {"modules": [module]}},
                "list_cargo": {"ok": True, "result": {"items": items}},
            }
        }

    async def check() -> None:
        service = Service()
        tracked = Tracked(cast(Gateway, service), industry, store, tmp_path)
        first = await tracked.read({})
        assert (first["reading"], first["schemas"][0]["state"]) == (True, "unknown")
        assert tracked.reading
        await tracked.reading
        second = await tracked.read({})
        assert (second["reading"], second["schemas"][0]["state"]) == (False, "chain")
        assert second["makes"][0] == "Exclave Utility Section"
        plan = await tracked.plan(" girder ", 30)
        assert (plan["schema"]["state"], plan["schema"]["steps"][0]["runs"]) == (
            "now",
            10,
        )
        assert (await tracked.plan("Nothing", 1))["schema"] is None
        marks.write_bytes(profile(b"\x24"))
        assert (await tracked.read({}))["schemas"] == []
        assert service.reads == [8]

        again = Service()  # a restarted host knows the recipes already
        restarted = Tracked(cast(Gateway, again), industry, store, tmp_path)
        marks.write_bytes(profile(b"\x2c\x05\x4c\x01\x06\x45"))
        assert len((await restarted.read({69: 300}))["schemas"]) == 2
        assert again.reads == []

        marks.unlink()
        assert (await restarted.read({}))["reason"] == "no_settings"

    asyncio.run(check())
    assert json.loads(store.read_text(encoding="utf-8")).keys() == {"8"}
