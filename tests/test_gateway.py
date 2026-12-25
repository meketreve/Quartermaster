import asyncio
from dataclasses import replace

import pytest
from fake_game import PLAYER, FakeGame, FakeVault

from quartermaster import gateway
from quartermaster.gateway import Gateway
from quartermaster.protocol import Row


def read(game: FakeGame, *names: str, vault: FakeVault | None = None) -> Row:
    service = Gateway(game, vault or FakeVault())
    return asyncio.run(service.read_commands([(name, {}) for name in names]))


def test_reads_share_a_message_but_slow_ones_go_alone() -> None:
    game = FakeGame()
    state = read(game, "get_vitals", "list_cargo", "list_recipes", "list_modules")
    assert game.frames == [
        ["get_vitals", "list_cargo"],
        ["list_recipes"],
        ["list_modules"],
    ]
    assert state["available"]
    assert all(r["result"]["echo"] == n for n, r in state["commands"].items())


def test_long_lists_stay_under_the_admission_rate() -> None:
    game = FakeGame()
    read(game, *(f"get_{i}" for i in range(18)))
    assert [len(f) for f in game.frames] == [8, 8, 2]


def test_one_refusal_does_not_hide_the_other_readings() -> None:
    game = FakeGame()
    game.errors = {"list_cargo": {"code": -32000, "message": "Not\nwhile  docked"}}
    commands = read(game, "list_cargo", "get_vitals")["commands"]
    error = "game refused this command: Not while docked"
    assert commands["list_cargo"] == {"ok": False, "error": error}
    assert commands["get_vitals"]["ok"]


def test_a_lost_message_is_read_once_more() -> None:
    game = FakeGame()
    game.lose = 1
    assert read(game, "get_vitals", "list_cargo")["available"]
    assert len(game.frames) == 2
    game.lose = 9
    assert not read(game, "get_vitals", "list_cargo")["available"]
    assert len(game.frames) == 4


@pytest.mark.parametrize(
    ("code", "reason"), [(-32002, "rate limit"), (-32001, "rejected")]
)
def test_a_refused_message_is_not_repeated(code: int, reason: str) -> None:
    game = FakeGame()
    game.whole = code
    state = read(game, "get_vitals", "list_cargo")
    assert not state["available"] and reason in state["reason"]
    assert len(game.frames) == 1


def test_without_access_nothing_is_sent() -> None:
    game = FakeGame()
    for vault in (FakeVault(None), FakeVault(("nav",))):
        state = read(game, "get_vitals", vault=vault)
        assert "observe access" in state["reason"]
    assert game.opened == 0


def test_the_same_question_is_asked_once_unless_something_was_done() -> None:
    async def go() -> None:
        game = FakeGame()
        game.delays = {"get_vitals": 0.1, "stop": 0.01}
        service = Gateway(game, FakeVault())
        asked = [asyncio.create_task(read_vitals(service)) for _ in range(3)]
        await asyncio.sleep(0.03)
        asked[0].cancel()  # the others still get their answer
        first, second = await asyncio.gather(*asked[1:])
        assert game.frames == [["get_vitals"]]
        assert first == second and first["commands"] is not second["commands"]

        early = asyncio.create_task(read_vitals(service))
        await asyncio.sleep(0.03)
        await service.run_command_scoped("stop", {}, "nav")
        await asyncio.gather(early, read_vitals(service))
        assert game.frames[1:].count(["get_vitals"]) == 2
        await service.close()
        assert game.opened == game.closed

    asyncio.run(go())


async def read_vitals(service: Gateway) -> Row:
    return await service.read_commands([("get_vitals", {})])


def test_slow_reads_and_actions_leave_other_reads_alone() -> None:
    async def go() -> None:
        game = FakeGame()
        game.delays = {"list_recipes": 0.3, "start_job": 0.3}
        service = Gateway(game, FakeVault())
        slow = asyncio.create_task(service.read_recipes_for_modules([7]))
        job = asyncio.create_task(
            service.run_command_scoped("start_job", {}, "industry")
        )
        await asyncio.sleep(0.05)
        assert (await read_vitals(service))["available"]
        assert not slow.done() and not job.done()
        assert (await slow)["modules"]["7"]["ok"] and (await job)["ok"]
        await service.close()

    asyncio.run(go())


def test_an_action_is_sent_once_and_says_when_it_is_unsure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(gateway.ACTION_S, "start_job", 0.05)

    async def go() -> None:
        game = FakeGame()
        service = Gateway(game, FakeVault())
        game.delays = {"start_job": 1}
        reply = await service.run_command_scoped("start_job", {}, "industry")
        assert "may have been applied" in reply["result"]["error"]
        game.delays = {}
        game.lose = 1
        reply = await service.run_command_scoped("start_job", {}, "industry")
        assert "may have been applied" in reply["result"]["error"]
        assert game.frames == [["start_job"]] * 2
        # A broken connection is not used again.
        assert (await service.run_command_scoped("start_job", {}, "industry"))["ok"]
        assert game.opened == 3

    asyncio.run(go())


def test_another_character_gets_a_new_connection() -> None:
    async def go() -> None:
        game = FakeGame()
        service = Gateway(game, FakeVault())
        await read_vitals(service)
        await read_vitals(service)
        assert game.opened == 1
        game.player = replace(PLAYER, instance="window-2")
        await read_vitals(service)
        assert (game.opened, game.closed) == (2, 1)
        assert service.player == game.player

    asyncio.run(go())
