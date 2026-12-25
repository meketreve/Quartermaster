"""The game's local API: JSON-RPC 2.0, one JSON document per message.

Nothing here knows how messages travel; `windows.py` opens the channel.
"""

import asyncio
import json
import math
from collections import deque
from dataclasses import dataclass
from typing import Any, NoReturn, Protocol, cast

from .errors import Denied, Failure, GrantRejected, RateLimited, Refused

Row = dict[str, Any]
Call = tuple[str, Row]

MAX_REQUEST = 64 * 1024
MAX_BATCH = 16
MAX_EARLY = 256
REPLY_S = 10.0
PAIR_S = 70.0  # the player has a minute to answer in the game
PROTOCOL = 1


def _no_repeats(pairs: list[tuple[str, Any]]) -> Row:
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("repeated key")
    return row


def _finite(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    return number


def parse(raw: bytes) -> object:
    return json.loads(
        raw,
        object_pairs_hook=_no_repeats,
        parse_float=_finite,
        parse_constant=_finite,
    )


def decode(raw: bytes) -> Row:
    """One JSON object, or a Failure or ValueError."""
    return row_of(parse(raw))


def encode(value: object) -> bytes:
    raw = json.dumps(value, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > MAX_REQUEST:
        raise Failure("The request is too large for the game.")
    return raw


def row_of(value: object) -> Row:
    if not isinstance(value, dict):
        raise Failure("The game sent an unexpected reply.")
    return cast(Row, value)


@dataclass(frozen=True)
class Player:
    """One character in one running game."""

    character: str
    character_id: str
    instance: str
    install: str = ""

    def same(self, other: "Player") -> bool:
        """The same character and installation, maybe after a game restart."""
        return (self.character_id, self.character, self.install) == (
            other.character_id,
            other.character,
            other.install,
        )


class Channel(Protocol):
    async def send(self, body: bytes) -> None: ...
    async def receive(self) -> bytes: ...
    def close(self) -> None: ...


def _raise(error: Row) -> NoReturn:
    data = error.get("data")
    detail = cast(Row, data).get("code") if isinstance(data, dict) else None
    match error.get("code"):
        case -32001 if detail == "scope_denied":
            raise Denied("permission denied")
        case -32001 if detail == "pairing_refused":
            raise Failure("Pairing was refused or expired in the game.")
        case -32001:
            raise GrantRejected("grant rejected or revoked")
        case -32000:
            raise Refused("game refused this command" + _why(error))
        case -32002:
            raise RateLimited("rate limited")
        case _:
            raise Failure("The game could not process the request.")


def _why(error: Row) -> str:
    """The game's own explanation, kept to one short printable line."""
    text = error.get("message")
    if not isinstance(text, str):
        return ""
    clean = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return f": {clean[:200]}" if clean else ""


def result_of(row: Row, ident: str) -> Row:
    if row.get("jsonrpc") != "2.0" or row.get("id") != ident:
        raise Failure("The game answered something else.")
    if "error" in row:
        _raise(row_of(row["error"]))
    return row_of(row.get("result"))


def event_of(row: Row) -> Row:
    """`event`, `time` and `payload` of a pushed notification."""
    params = row_of(row.get("params"))
    if row.get("method") != "event" or not isinstance(params.get("event"), str):
        raise Failure("The game pushed something that is not an event.")
    row_of(params.get("payload"))
    return params


class Link:
    """One open channel. Callers take turns: one request at a time."""

    def __init__(self, channel: Channel) -> None:
        self.channel = channel
        self._last = 0

    def _request(self, method: str, params: Row) -> Row:
        self._last += 1
        ident = str(self._last)
        return {"jsonrpc": "2.0", "id": ident, "method": method, "params": params}

    async def ask(self, method: str, seconds: float = REPLY_S, **params: Any) -> Row:
        request = self._request(method, params)
        async with asyncio.timeout(seconds):
            await self.channel.send(encode(request))
            reply = await self.channel.receive()
        return result_of(decode(reply), request["id"])

    async def greet(self) -> None:
        if (await self.ask("handshake", ctl_version="1.0.0")).get(
            "protocol"
        ) != PROTOCOL:
            raise Failure("This game version speaks another protocol.")
        await self.ask("ping")

    async def call(self, auth: Row, call: Call, seconds: float = REPLY_S) -> Row:
        name, arguments = call
        return await self.ask(
            "call", seconds, auth=auth, command=name, arguments=arguments
        )

    async def read_many(
        self, auth: Row, calls: list[Call], seconds: float
    ) -> list[Row | Failure]:
        """Several reads in one message, each with its own outcome.

        Never an action: a lost reply would hide whether it happened.
        """
        if not 0 < len(calls) <= MAX_BATCH:
            raise ValueError("batch size")
        requests = [
            self._request("call", {"auth": auth, "command": name, "arguments": args})
            for name, args in calls
        ]
        async with asyncio.timeout(seconds):
            await self.channel.send(encode(requests))
            answer = parse(await self.channel.receive())
        if isinstance(answer, dict):  # the message as a whole was turned down
            _raise(row_of(cast(Row, answer).get("error")))
        if not isinstance(answer, list):
            raise Failure("The game sent an unexpected reply.")
        rows = [row_of(row) for row in cast(list[object], answer)]
        by_id = {row.get("id"): row for row in rows}
        if len(rows) != len(requests) or by_id.keys() != {r["id"] for r in requests}:
            raise Failure("The game answered something else.")
        found: list[Row | Failure] = []
        for request in requests:
            try:
                found.append(result_of(by_id[request["id"]], request["id"]))
            except Failure as failure:
                found.append(failure)
        return found

    async def subscribe(self, auth: Row) -> "Events":
        """Give this channel over to events. Nothing else may use it afterwards."""
        request = self._request("subscribe", {"auth": auth})
        early: deque[Row] = deque()
        async with asyncio.timeout(REPLY_S):
            await self.channel.send(encode(request))
            row = decode(await self.channel.receive())
            while "method" in row:  # an event may overtake the answer
                if len(early) >= MAX_EARLY:
                    raise Failure("Too many events before the subscription.")
                early.append(event_of(row))
                row = decode(await self.channel.receive())
        result_of(row, request["id"])
        return Events(self.channel, early)


class Events:
    def __init__(self, channel: Channel, early: deque[Row]) -> None:
        self._channel = channel
        self._early = early

    async def next(self) -> Row:
        """The next event, however long it takes."""
        if self._early:
            return self._early.popleft()
        return event_of(decode(await self._channel.receive()))
