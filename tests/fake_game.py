"""A game in memory: answers like the real one, and can be told to misbehave."""

import asyncio
import json
from collections.abc import Callable

from quartermaster.access import SCOPES, Grant
from quartermaster.protocol import Player, Row

PLAYER = Player("Fixture", "1", "window-1", "C:\\Game")
TOKEN = "fixture-secret"


class FakeVault:
    def __init__(self, scopes: tuple[str, ...] | None = SCOPES) -> None:
        self.grant = Grant(PLAYER.character, TOKEN, scopes) if scopes else None

    def load(self, player: Player) -> Grant | None:
        return self.grant

    def save(self, player: Player, grant: Grant) -> None:
        self.grant = grant


class FakeGame:
    def __init__(self) -> None:
        self.player = PLAYER
        self.opened = 0
        self.closed = 0
        self.frames: list[list[str]] = []  # commands, by message
        self.errors: dict[str, Row] = {}
        self.delays: dict[str, float] = {}
        self.lose = 0  # messages to drop the connection on
        self.whole: int | None = None  # refuse whole messages with this code
        self.pairing: Callable[[Row], Row] | None = None

    async def find(self) -> Player:
        return self.player

    async def open(self, player: Player) -> "FakeChannel":
        self.opened += 1
        return FakeChannel(self)

    def answer(self, row: Row) -> Row:
        reply: Row = {"jsonrpc": "2.0", "id": row["id"]}
        match row["method"]:
            case "handshake":
                return {**reply, "result": {"protocol": 1}}
            case "ping":
                return {**reply, "result": {"pong": True}}
            case "pair":
                assert self.pairing
                return {**reply, **self.pairing(row["params"])}
            case _:
                name = row["params"]["command"]
                assert row["params"]["auth"]["token"] == TOKEN
                if error := self.errors.get(name):
                    return {**reply, "error": error}
                return {**reply, "result": {"echo": name, **row["params"]["arguments"]}}


class FakeChannel:
    def __init__(self, game: FakeGame) -> None:
        self.game = game
        self.reply = b""
        self.open = True

    async def send(self, body: bytes) -> None:
        assert self.open
        game = self.game
        sent: Row | list[Row] = json.loads(body)
        rows = sent if isinstance(sent, list) else [sent]
        names = [r["params"]["command"] for r in rows if r["method"] == "call"]
        if names:
            game.frames.append(names)
            if pause := max(game.delays.get(n, 0) for n in names):
                await asyncio.sleep(pause)
            if game.lose:
                game.lose -= 1
                raise EOFError
            if game.whole:
                error: Row = {"code": game.whole, "data": {}}
                self.reply = json.dumps(
                    {"jsonrpc": "2.0", "id": None, "error": error}
                ).encode()
                return
        # Replies may come back in any order.
        replies = [game.answer(r) for r in reversed(rows)]
        self.reply = json.dumps(
            replies if isinstance(sent, list) else replies[0]
        ).encode()

    async def receive(self) -> bytes:
        return self.reply

    def close(self) -> None:
        self.open = False
        self.game.closed += 1
