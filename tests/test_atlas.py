from __future__ import annotations

import asyncio
from pathlib import Path

from quartermaster.atlas import PAGE, Atlas

Row = dict[str, object]


class Game:
    """Fake map with the live limits: 25 per page, resources only if visited."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Row]] = []
        self.now = 1000.0
        self.available = True
        self.systems: list[Row] = [
            {
                "id": 100 + n,
                "name": f"A{n:02d}|N11",
                "visited": n == 30,
                "distance_ly": float(n),
                "stargate_jumps": 1,
            }
            for n in range(40)
        ]

    async def read(self, calls: list[tuple[str, Row]]) -> dict[str, object]:
        name, args = calls[0]
        self.calls.append((name, args))
        if not self.available:
            return {"available": False, "reason": "Ghost rate limit reached."}
        if name == "list_known_systems":
            query = str(args.get("query", ""))
            matching = [s for s in self.systems if query in str(s["name"])]
            result: Row = {
                "here": {"id": 1, "name": "HOME"},
                "known_systems": len(self.systems) + 1,
                "total_matching": len(matching),
                "systems": matching[:PAGE],
            }
        elif name == "get_system_map":
            assert args["solar_system_id"] in {1, 130}
            result = {
                "resource_potential": 5,
                "composition": [{"category": "Metallic", "fraction": 0.4}],
            }
        else:
            result = {"body": [{"caption": "Planets", "text": "2"}]}
        return {"available": True, "commands": {name: {"ok": True, "result": result}}}

    def atlas(self, store: Path) -> Atlas:
        return Atlas(self.read, store, clock=lambda: self.now, pause_s=0)


def test_unions_pages_and_reads_only_visited(tmp_path: Path) -> None:
    game = Game()
    atlas = game.atlas(tmp_path / "atlas.json")
    asyncio.run(atlas.collect())
    status = atlas.status()
    systems = {s["name"]: s for s in status["systems"]}  # pyright: ignore
    assert status["error"] is None
    assert len(systems) == 41  # pyright: ignore
    assert systems["A30|N11"]["details"]["composition"] == {"Metallic": 0.4}
    assert systems["HOME"]["details"]["potential"] == 5
    assert systems["A05|N11"]["details"] is None


def test_reload_keeps_data_and_skips_fresh_reads(tmp_path: Path) -> None:
    game = Game()
    asyncio.run(game.atlas(tmp_path / "atlas.json").collect())
    again = game.atlas(tmp_path / "atlas.json")
    assert len(again.status()["systems"]) == 41  # pyright: ignore
    game.calls.clear()
    asyncio.run(again.collect())
    maps = [a["solar_system_id"] for n, a in game.calls if n == "get_system_map"]
    assert maps == [1]


def test_failure_is_reported_and_keeps_old_data(tmp_path: Path) -> None:
    game = Game()
    atlas = game.atlas(tmp_path / "atlas.json")
    asyncio.run(atlas.collect())
    game.available = False
    asyncio.run(atlas.collect())
    assert atlas.status()["error"] == "Ghost rate limit reached."
    assert len(atlas.status()["systems"]) == 41  # pyright: ignore
