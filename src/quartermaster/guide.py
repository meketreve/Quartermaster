"""Lines in the game's space view: green to a picked contact, red to threats.

`draw_line` only shows on this client and fades by itself, so the host redraws it
while it is wanted. Needs "Let programs draw debug lines" ticked in the game.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import secrets
from collections.abc import Awaitable, Callable
from typing import cast

from aiohttp import web

from .errors import Failure
from .gateway import Gateway
from .protocol import Row, decode

LIMIT = 100  # nearest contacts offered
KEY = "quartermaster-guide"
COLOR = "#33ff66"
WIDTH = 4.0
MOVING_S, STILL_S = 1.0, 8.0  # between redraws
LINGER_S = 20.0  # outlives a few slow answers from the game
THREATS = 5  # red lines at once
RED = "#ff3030"
THREAT_S = 2.0  # as often as the alarm looks
THREAT_LINGER_S = 8.0
MISSES = 3  # complete readings without the target before giving up

Read = Callable[[list[tuple[str, Row]]], Awaitable[dict[str, object]]]
Draw = Callable[[str, Row], Awaitable[dict[str, object]]]


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[Row]:
    if not isinstance(value, list):
        return []
    return [cast(Row, v) for v in cast("list[object]", value) if isinstance(v, dict)]


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _point(value: object) -> list[float] | None:
    if isinstance(value, dict):
        value = [cast(Row, value).get(axis) for axis in "xyz"]
    if not isinstance(value, list):
        return None
    numbers = [_number(v) for v in cast("list[object]", value)]
    if len(numbers) != 3 or None in numbers:
        return None
    return cast("list[float]", numbers)


def line(ship: Row, contact: Row) -> Row | None:
    """From the ship's centre to the near surface of the contact."""
    start = _point(ship.get("position"))
    gap, azimuth, elevation = (
        _number(contact.get(k)) for k in ("distance", "azimuth", "elevation")
    )
    if start is None or gap is None or azimuth is None or elevation is None:
        return None
    # Azimuth runs from +X toward +Z. Elevation is above XZ.
    a, e = math.radians(azimuth), math.radians(elevation)
    reach = max(0.0, gap) + (_number(ship.get("radius")) or 0.0)
    way = (math.cos(e) * math.cos(a), math.sin(e), math.cos(e) * math.sin(a))
    end = [s + reach * w for s, w in zip(start, way, strict=True)]
    return dict(zip(("x1", "y1", "z1", "x2", "y2", "z2"), start + end, strict=True))


def ray(ship: Row, heading: Row) -> Row | None:
    """From the ship to where `get_direction` puts the object's centre."""
    start, way = _point(ship.get("position")), _point(heading.get("direction"))
    reach = _number(heading.get("centre_distance"))
    if start is None or way is None or reach is None:
        return None
    end = [s + reach * w for s, w in zip(start, way, strict=True)]
    return dict(zip(("x1", "y1", "z1", "x2", "y2", "z2"), start + end, strict=True))


async def _erase(draw: Draw, key: str, path: Row) -> None:
    """Drop one line. `clear_lines` would take the others with it."""
    faint = {"color": "#00000000", "width": 0.5, "seconds": 0.05}
    await draw("draw_line", {**path, **faint, "key": key})


class Warnings:
    """A red line to each threat of the proximity alarm; thicker once it aims at you."""

    def __init__(
        self,
        read: Read,
        draw: Draw,
        threats: Callable[[], dict[str, bool]],  # ball id -> aiming at you
        tell: Callable[[str], None],
    ) -> None:
        self._read = read
        self._draw = draw
        self._threats = threats
        self._tell = tell
        self._drawn: dict[str, Row] = {}

    async def _ask(self, command: str, arguments: Row) -> Row:
        commands = _row((await self._read([(command, arguments)])).get("commands"))
        reply = _row(commands.get(command))
        return _row(reply.get("result")) if reply.get("ok") else {}

    async def tick(self) -> None:
        """Asks the game nothing while there is no threat."""
        wanted = dict(list(self._threats().items())[:THREATS])
        for ball in self._drawn.keys() - wanted.keys():
            await _erase(
                self._draw, f"quartermaster-threat-{ball}", self._drawn.pop(ball)
            )
        if not wanted:
            return
        ship = await self._ask("get_ship_state", {})
        for ball, aiming in wanted.items():
            path = ray(ship, await self._ask("get_direction", {"ball_id": ball}))
            if path is None:
                continue
            reply = await self._draw(
                "draw_line",
                {
                    **path,
                    "color": RED,
                    "width": 6.0 if aiming else 3.0,
                    "seconds": THREAT_LINGER_S,
                    "key": f"quartermaster-threat-{ball}",
                },
            )
            if reply.get("ok"):
                self._drawn[ball] = path
                self._tell("")
            elif "refused" in str(reply.get("error")):
                self._tell("the game refused the line")

    async def run(self, closing: asyncio.Event) -> None:
        while not closing.is_set():
            with contextlib.suppress(Exception):  # the next look tries again
                await self.tick()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(closing.wait(), THREAT_S)


class Guide:
    def __init__(self, read: Read, draw: Draw) -> None:
        self._read = read
        self._draw = draw
        self._ids: dict[str, str] = {}  # ball id -> the opaque id the viewer sees
        self._offered: dict[str, Row] = {}  # opaque id -> contact
        self._target: tuple[str, Row] | None = None
        self._changed = asyncio.Event()
        self._path: Row | None = None
        self._misses = 0
        self._distance: float | None = None
        self.state = "off"  # off, on, waiting, refused, gone

    def status(self) -> Row:
        return {
            "state": self.state,
            "target": self._target
            and {
                "id": self._target[0],
                "name": self._target[1].get("type_name"),
                "distance_m": self._distance,
            },
        }

    async def contacts(self) -> list[Row] | None:
        """What can be picked, nearest first. None while the game is unreadable."""
        found = _row(
            _row(
                (await self._read([("list_overview", {"limit": LIMIT})])).get(
                    "commands"
                )
            ).get("list_overview")
        )
        if not found.get("ok"):
            return None
        self._offered = {}
        listed: list[Row] = []
        for contact in _rows(_row(found.get("result")).get("objects")):
            ball = contact.get("ball_id")
            if ball is None:
                continue
            key = self._ids.setdefault(str(ball), secrets.token_hex(8))
            self._offered[key] = contact
            listed.append(
                {
                    "id": key,
                    "name": contact.get("type_name"),
                    "group": contact.get("group_name"),
                    "distance_m": _number(contact.get("distance")),
                    "lootable": contact.get("lootable") is True,
                }
            )
        kept = {str(c.get("ball_id")) for c in self._offered.values()}
        if self._target:
            kept.add(str(self._target[1].get("ball_id")))
        self._ids = {ball: key for ball, key in self._ids.items() if ball in kept}
        return listed

    def aim(self, key: str | None) -> None:
        if key is None:
            self._target, self.state = None, "off"
        elif contact := self._offered.get(key):
            self._target, self.state = (key, contact), "waiting"
            self._distance = _number(contact.get("distance"))
        else:
            raise ValueError("unknown contact")
        self._misses = 0
        self._changed.set()

    async def tick(self) -> float:
        """Draw once. Returns the seconds until the next drawing."""
        if self._target is None:
            return STILL_S
        aimed = self._target
        ball = aimed[1].get("ball_id")
        replies = _row(
            (
                await self._read(
                    [("get_ship_state", {}), ("list_overview", {"ball_id": ball})]
                )
            ).get("commands")
        )
        if self._target is not aimed:
            return 0
        ship, seen = (
            _row(replies.get("get_ship_state")),
            _row(replies.get("list_overview")),
        )
        if not ship.get("ok") or not seen.get("ok"):
            self.state = "waiting"
            return MOVING_S * 2
        # Ball ids are reused after a jump: the type must match as well.
        contact = next(
            (
                o
                for o in _rows(_row(seen.get("result")).get("objects"))
                if str(o.get("ball_id")) == str(ball)
                and o.get("type_name") == aimed[1].get("type_name")
            ),
            None,
        )
        if contact is None:
            self._misses += 1
            self.state = "waiting"
            if self._misses >= MISSES:
                self._target, self.state = None, "gone"
            return MOVING_S * 2
        self._misses = 0
        state = _row(ship.get("result"))
        path = line(state, contact)
        if path is None:
            self.state = "waiting"
            return MOVING_S * 2
        before, self._distance = self._distance, _number(contact.get("distance"))
        drawn = await self._draw(
            "draw_line",
            {**path, "color": COLOR, "width": WIDTH, "seconds": LINGER_S, "key": KEY},
        )
        if self._target is not aimed:
            return 0
        if drawn.get("ok"):
            self.state = "on"
            self._path = path
        elif "refused" in str(drawn.get("error")):
            self.state = "refused"  # most likely the box is not ticked in the game
            return STILL_S
        else:
            self.state = "waiting"
            return MOVING_S * 2
        still = (_number(state.get("speed")) or 0.0) < 1 and (
            before is not None
            and self._distance is not None
            and abs(before - self._distance) < 1
        )
        return STILL_S if still else MOVING_S

    async def run(self, closing: asyncio.Event) -> None:
        ending = asyncio.ensure_future(closing.wait())
        try:
            while not closing.is_set():
                self._changed.clear()
                wait: float | None = None
                if self._target is not None:
                    try:
                        wait = await self.tick()
                    except Exception:  # one bad reading must not end the guide
                        self.state, wait = "waiting", MOVING_S * 2
                if self._target is None and self._path:
                    path, self._path = self._path, None
                    await _erase(self._draw, KEY, path)
                changed = asyncio.ensure_future(self._changed.wait())
                await asyncio.wait(
                    {changed, ending},
                    timeout=wait,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                changed.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await changed
        finally:
            ending.cancel()


def drawer(service: Gateway) -> Draw:
    async def draw(command: str, arguments: Row) -> dict[str, object]:
        return await service.run_command_scoped(command, arguments, scope="ui")

    return draw


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
) -> Callable[[asyncio.Event], Awaitable[None]]:
    guide = Guide(service.read_commands, drawer(service))

    async def api(request: web.Request) -> web.Response:
        check_host(request)
        body: Row = {}
        if request.method == "GET":
            if request.query.get("list") == "1":
                body["contacts"] = await guide.contacts()
        else:
            if (
                request.headers.get("Origin") != f"{request.scheme}://{request.host}"
                or request.headers.get("X-Quartermaster") != "guide"
                or request.content_type != "application/json"
            ):
                raise web.HTTPForbidden()
            try:
                key = decode(await request.read())["id"]
                if key is not None and not isinstance(key, str):
                    raise ValueError("bad contact")
                guide.aim(key)
            except (Failure, KeyError, ValueError, RecursionError):
                raise web.HTTPBadRequest() from None
        return web.json_response(
            {**guide.status(), **body}, headers={"Cache-Control": "no-store"}
        )

    app.router.add_get("/api/guide", api)
    app.router.add_post("/api/guide", api)
    return guide.run
