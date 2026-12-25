import asyncio
from collections.abc import Callable

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from fake_game import PLAYER, TOKEN, FakeGame, FakeVault

from quartermaster import events
from quartermaster.gateway import Gateway
from quartermaster.protocol import Player, Row, decode, encode


def event(name: str, **payload: object) -> bytes:
    params = {"event": name, "time": 1.5, "payload": payload}
    return encode({"jsonrpc": "2.0", "method": "event", "params": params})


class Stream:
    def __init__(self, game: "Game"):
        self.game = game
        self.frames: asyncio.Queue[bytes | None] = asyncio.Queue()

    async def send(self, body: bytes) -> None:
        row = decode(body)
        reply: Row = {"jsonrpc": "2.0", "id": row["id"]}
        match row["method"]:
            case "handshake":
                self.frames.put_nowait(encode({**reply, "result": {"protocol": 1}}))
            case "ping":
                self.frames.put_nowait(encode({**reply, "result": {"pong": True}}))
            case _:
                assert row["method"] == "subscribe"
                auth = {"character": PLAYER.character, "token": TOKEN}
                assert row["params"] == {"auth": auth}
                self.game.subscriptions += 1
                if self.game.error:
                    error = {"code": -32001, "data": {"code": self.game.error}}
                    self.frames.put_nowait(encode({**reply, "error": error}))
                    return
                # An event may overtake the acknowledgement.
                self.frames.put_nowait(event("fuel_low", fuel=1))
                self.frames.put_nowait(encode({**reply, "result": {"events": []}}))

    async def receive(self) -> bytes:
        frame = await self.frames.get()
        if frame is None:
            raise EOFError
        return frame

    def close(self) -> None:
        self.game.open_now -= 1


class Game:
    def __init__(self) -> None:
        self.error = ""
        self.subscriptions = 0
        self.open_now = 0
        self.streams: list[Stream] = []

    async def find(self) -> Player:
        return PLAYER

    async def open(self, player: Player) -> Stream:
        stream = Stream(self)
        self.streams.append(stream)
        self.open_now += 1
        return stream


def feed_for(game: Game) -> events.EventFeed:
    return events.EventFeed(Gateway(game, FakeVault()))


async def until(ready: Callable[[], bool]) -> None:
    async with asyncio.timeout(2):
        while not ready():
            await asyncio.sleep(0.005)


def test_streams_reconnects_and_stops(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(events, "FIRST_RETRY_S", 0.01)

    async def run() -> None:
        game = Game()
        feed = feed_for(game)
        feed.wanted.set()
        seen: list[str] = []

        def broken(row: Row) -> None:
            raise RuntimeError("listener bug")

        feed.listen(broken)
        remove = feed.listen(lambda row: seen.append(row["event"]))
        closing = asyncio.Event()
        task = asyncio.create_task(feed.run(closing))
        await until(lambda: feed.sequence == 1)
        game.streams[0].frames.put_nowait(event("object_added", ball_id=1))
        game.streams[0].frames.put_nowait(event("game_message", text="x" * 900))
        await until(lambda: feed.sequence == 3)
        assert seen == ["fuel_low", "object_added", "game_message"]
        rows = feed.recent(1)["events"]
        assert [r["event"] for r in rows] == ["game_message"]
        assert len(rows[0]["payload"]["text"]) == events.TEXT_LIMIT
        assert feed.state == "connected"

        remove()
        game.streams[0].frames.put_nowait(None)
        await until(lambda: game.subscriptions == 2 and feed.sequence == 4)
        assert len(seen) == 3

        closing.set()
        async with asyncio.timeout(2):
            await task
        assert feed.state == "stopped" and game.open_now == 0

    asyncio.run(run())


def test_rejected_grant_is_not_replayed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(events, "FIRST_RETRY_S", 0.01)
    monkeypatch.setattr(events, "MAX_RETRY_S", 0.01)

    async def run() -> None:
        game = Game()
        game.error = "not_paired"
        feed = feed_for(game)
        feed.wanted.set()
        closing = asyncio.Event()
        task = asyncio.create_task(feed.run(closing))
        await asyncio.sleep(0.15)
        assert game.subscriptions == 1
        assert feed.reason and TOKEN not in feed.reason
        closing.set()
        await task

    asyncio.run(run())


def test_endpoint():
    async def run() -> None:
        app = web.Application()
        service = Gateway(FakeGame(), FakeVault())
        events.register(app, service, lambda request: None)
        heard: list[Row] = []
        events.add_listener(app, heard.append)
        app[events.FEED].publish({"event": "attacked_by", "payload": {"ball_id": 7}})
        async with TestClient(TestServer(app)) as client:
            body = await (await client.get("/api/events")).json()
            assert body["latest"] == 1 and body["events"][0]["event"] == "attacked_by"
            body = await (await client.get("/api/events?after=1")).json()
            assert body["events"] == []
            assert (await client.get("/api/events?after=x")).status == 400
        assert heard[0]["payload"] == {"ball_id": 7}

    asyncio.run(run())
