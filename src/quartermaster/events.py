"""Real-time game events over a connection of their own."""

import asyncio
import logging
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, cast

from aiohttp import web

from .errors import Denied, Failure, GrantRejected, RateLimited
from .gateway import Gateway
from .protocol import Row

SCOPE = "observe"
RING = 200
TEXT_LIMIT = 500
# Frequent scene churn: delivered to listeners, kept out of the viewer's ring.
NOISY = frozenset({"object_added", "object_removed"})
FIRST_RETRY_S = 1.0
MAX_RETRY_S = 30.0
LIMITED_RETRY_S = 60.0
# A silent stream says nothing about the session, so check it between events.
CHECK_S = 15.0
# A subscription that lasted this long earns a quick first retry again.
SETTLED_S = 30.0

Listener = Callable[[Row], None]
Check = Callable[[web.Request], None]

log = logging.getLogger(__name__)


def _short(value: Any) -> Any:
    if isinstance(value, str):
        return value[:TEXT_LIMIT]
    if isinstance(value, dict):
        return {k: _short(v) for k, v in cast(Row, value).items()}
    if isinstance(value, list):
        return [_short(v) for v in cast(list[object], value)[:50]]
    return value


class EventFeed:
    """Subscribe, remember recent events and fan them out until closed."""

    def __init__(self, gateway: Gateway) -> None:
        self._gateway = gateway
        self._ring: deque[Row] = deque(maxlen=RING)
        self._listeners: list[Listener] = []
        self.session = uuid.uuid4().hex
        self.sequence = 0
        self.state = "stopped"
        self.reason: str | None = None
        # No second game connection until a viewer or host code asks for events.
        self.wanted = asyncio.Event()

    def listen(self, listener: Listener) -> Callable[[], None]:
        """Call `listener` for every event. It runs on the reader: return quickly.

        The row holds `seq`, `event`, `time` (game wall clock), `received` (host
        wall clock) and `payload` (untrusted text). Returns a function that removes
        the listener.
        """
        self._listeners.append(listener)
        self.wanted.set()

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    def recent(self, after: int = 0) -> Row:
        return {
            "session": self.session,
            "state": self.state,
            "reason": self.reason,
            "latest": self.sequence,
            "events": [row for row in self._ring if row["seq"] > after],
        }

    def publish(self, params: Row) -> None:
        self.sequence += 1
        row: Row = {
            "seq": self.sequence,
            "event": params["event"],
            "time": params.get("time"),
            "received": time.time(),
            "payload": params["payload"],
        }
        if row["event"] not in NOISY:
            self._ring.append({**row, "payload": _short(row["payload"])})
        for listener in tuple(self._listeners):
            try:
                listener(row)
            except Exception:
                log.exception("Event listener failed.")

    async def run(self, closing: asyncio.Event) -> None:
        delay = FIRST_RETRY_S
        rejected: object = None
        waits = [asyncio.ensure_future(e.wait()) for e in (closing, self.wanted)]
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in waits:
                task.cancel()
            await asyncio.gather(*waits, return_exceptions=True)
        try:
            while not closing.is_set():
                self.state = "connecting"
                wait = delay
                started: float | None = None
                grant = None
                try:
                    target, grant = await self._gateway.authorize(SCOPE)
                    if grant == rejected:
                        # Never replay a rejected token. Wait for a new pairing.
                        raise Denied("Grant rejected or revoked.")
                    link = await self._gateway.connect(target)
                    try:
                        stream = await link.subscribe(grant.auth())
                        self.state, self.reason = "connected", None
                        started = time.monotonic()
                        await self._read(stream.next, target, closing)
                    finally:
                        link.channel.close()
                except asyncio.CancelledError:
                    raise
                except GrantRejected as exc:
                    rejected = grant
                    self.reason = str(exc)
                except RateLimited as exc:
                    wait = LIMITED_RETRY_S
                    self.reason = str(exc)
                except Failure as exc:
                    self.reason = str(exc)
                except (OSError, EOFError, ValueError, RecursionError, TimeoutError):
                    self.reason = "Event connection lost."
                except Exception:
                    log.exception("Event feed failed.")
                    self.reason = "Event connection lost."
                if closing.is_set():
                    break
                if started is not None and time.monotonic() - started >= SETTLED_S:
                    delay = wait = FIRST_RETRY_S
                self.state = "waiting"
                try:
                    async with asyncio.timeout(wait):
                        await closing.wait()
                except TimeoutError:
                    delay = min(delay * 2, MAX_RETRY_S)
        finally:
            self.state = "stopped"

    async def _read(
        self,
        receive: Callable[[], Awaitable[Row]],
        target: object,
        closing: asyncio.Event,
    ) -> None:
        stop = asyncio.ensure_future(closing.wait())
        reading: asyncio.Future[Row] | None = None
        checked = time.monotonic()
        try:
            while True:
                reading = reading or asyncio.ensure_future(receive())
                await asyncio.wait(
                    {reading, stop},
                    timeout=CHECK_S,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if reading.done():
                    self.publish(reading.result())
                    reading = None
                if closing.is_set():
                    return
                if time.monotonic() - checked >= CHECK_S:
                    if await self._gateway.game.find() != target:
                        raise Failure("Game session changed.")
                    checked = time.monotonic()
        finally:
            for task in (reading, stop):
                if task is not None:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)


FEED = web.AppKey("event_feed", EventFeed)


def add_listener(app: web.Application, listener: Listener) -> Callable[[], None]:
    """Host code: observe each game event after `register`. Returns a remover."""
    return app[FEED].listen(listener)


def register(
    app: web.Application, service: Gateway, check_host: Check
) -> Callable[[asyncio.Event], Awaitable[None]]:
    feed = EventFeed(service)
    app[FEED] = feed

    async def recent(request: web.Request) -> web.Response:
        check_host(request)
        try:
            after = int(request.query.get("after", "0"))
        except ValueError:
            raise web.HTTPBadRequest() from None
        feed.wanted.set()
        return web.json_response(
            feed.recent(after), headers={"Cache-Control": "no-store"}
        )

    app.router.add_get("/api/events", recent)
    return feed.run
