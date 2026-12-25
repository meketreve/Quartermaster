import asyncio

import pytest
from fake_game import PLAYER, TOKEN, FakeGame, FakeVault

from quartermaster.access import Grant, pair
from quartermaster.errors import Failure
from quartermaster.protocol import Row, decode, encode


@pytest.mark.parametrize("raw", [b"[]", b'{"a":1,"a":2}', b'{"a":NaN}', b"{", b"\xff"])
def test_odd_replies_are_failures(raw: bytes) -> None:
    with pytest.raises((Failure, ValueError)):
        decode(raw)


def test_requests_have_a_limit() -> None:
    with pytest.raises(Failure):
        encode({"text": "x" * 70_000})


def test_pairing_saves_what_was_granted_and_never_shows_the_token() -> None:
    game, vault = FakeGame(), FakeVault(None)

    def answer(asked: Row) -> Row:
        assert "wallet" not in asked["scopes"]
        granted = {"character": PLAYER.character, "token": TOKEN, "scopes": ["observe"]}
        return {"result": granted}

    game.pairing = answer
    report = asyncio.run(pair(game, vault, ("observe", "nav")))
    assert report["declined"] == ["nav"]
    assert vault.grant == Grant(PLAYER.character, TOKEN, ("observe",))
    assert TOKEN not in str(report) + repr(vault.grant)
    assert game.opened == game.closed


def test_a_refused_pairing_saves_nothing() -> None:
    game, vault = FakeGame(), FakeVault(None)
    error = {"code": -32001, "data": {"code": "pairing_refused"}}
    game.pairing = lambda _: {"error": error}
    with pytest.raises(Failure, match="refused or expired"):
        asyncio.run(pair(game, vault))
    assert vault.grant is None
