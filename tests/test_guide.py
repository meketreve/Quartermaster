from __future__ import annotations

import asyncio

import pytest

from quartermaster.guide import MOVING_S, STILL_S, Guide, Warnings, line
from quartermaster.protocol import Row


class Game:
    def __init__(self) -> None:
        self.ship: Row = {"position": [10.0, 0.0, 0.0], "radius": 5.0, "speed": 0.0}
        self.objects: list[Row] = [
            {
                "ball_id": "7",
                "type_name": "Bone",
                "group_name": "Asteroid",
                "distance": 95.0,
                "azimuth": 90.0,
                "elevation": 0.0,
            }
        ]
        self.sent: list[tuple[str, Row]] = []
        self.error: str | None = None
        self.asked = 0

    async def read(self, calls: list[tuple[str, Row]]) -> dict[str, object]:
        self.asked += len(calls)
        answers: dict[str, Row] = {
            "get_ship_state": self.ship,
            "list_overview": {"objects": self.objects},
            "get_direction": {"direction": [0.0, 0.0, 1.0], "centre_distance": 50.0},
        }
        return {"commands": {n: {"ok": True, "result": answers[n]} for n, _ in calls}}

    async def draw(self, command: str, arguments: Row) -> dict[str, object]:
        self.sent.append((command, arguments))
        return {"ok": not self.error, "error": self.error}


async def aimed(game: Game) -> Guide:
    guide = Guide(game.read, game.draw)
    contacts = await guide.contacts()
    assert contacts and "ball_id" not in contacts[0]
    guide.aim(contacts[0]["id"])
    return guide


def test_line_ends_at_the_near_surface() -> None:
    game = Game()
    path = line(game.ship, game.objects[0])
    assert path is not None
    assert [round(v, 6) for v in path.values()] == [10, 0, 0, 10, 0, 100]
    assert line({"position": None}, game.objects[0]) is None


def test_redraws_faster_while_moving_and_reports_refusal() -> None:
    async def go() -> None:
        game = Game()
        guide = await aimed(game)
        assert await guide.tick() == STILL_S
        assert guide.state == "on"
        game.ship["speed"] = 50.0
        assert await guide.tick() == MOVING_S
        assert len({s[1]["key"] for s in game.sent}) == 1
        game.error = "game refused this command"
        await guide.tick()
        assert guide.state == "refused"

    asyncio.run(go())


def test_gives_up_on_a_contact_that_left_or_changed_type() -> None:
    async def go() -> None:
        game = Game()
        guide = await aimed(game)
        game.objects[0] = {**game.objects[0], "type_name": "Stargate"}
        for _ in range(3):
            await guide.tick()
        assert (guide.state, guide.status()["target"]) == ("gone", None)
        assert not game.sent

    asyncio.run(go())


def test_turning_it_off_clears_the_line() -> None:
    async def go() -> None:
        game = Game()
        guide = await aimed(game)
        closing = asyncio.Event()
        task = asyncio.ensure_future(guide.run(closing))
        await asyncio.sleep(0.05)
        guide.aim(None)
        await asyncio.sleep(0.05)
        closing.set()
        await asyncio.wait_for(task, 1)
        assert [a["seconds"] for _, a in game.sent] == [20.0, 0.05]
        assert len({a["key"] for _, a in game.sent}) == 1
        with pytest.raises(ValueError):
            guide.aim("nope")

    asyncio.run(go())


def test_red_lines_follow_the_threats_and_go_away_with_them() -> None:
    async def go() -> None:
        game = Game()
        threats: dict[str, bool] = {}
        told: list[str] = []
        red = Warnings(game.read, game.draw, lambda: threats, told.append)
        await red.tick()
        assert (game.asked, game.sent) == (0, [])
        threats.update({"8": True, "9": False})
        await red.tick()
        assert [a["width"] for _, a in game.sent] == [6.0, 3.0]
        assert (game.sent[0][1]["x2"], game.sent[0][1]["z2"]) == (10.0, 50.0)
        del threats["8"]
        game.sent.clear()
        await red.tick()
        assert [(a["key"], a["seconds"]) for _, a in game.sent] == [
            ("quartermaster-threat-8", 0.05),
            ("quartermaster-threat-9", 8.0),
        ]
        game.error = "game refused this command"
        await red.tick()
        assert told[-1] == "the game refused the line"

    asyncio.run(go())
