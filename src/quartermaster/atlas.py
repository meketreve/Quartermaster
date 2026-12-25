"""Personal atlas of the systems the pilot's star map knows.

Read only. The game lists at most 25 systems per query and shows resources only
for visited ones, so a refresh unions several queries and keeps what it has seen.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

Row = dict[str, object]
Read = Callable[[list[tuple[str, Row]]], Awaitable[dict[str, object]]]

PAGE = 25
QUERIES = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STALE_S = 6 * 3600.0
PAUSE_S = 0.2


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[Row]:
    return (
        [_row(v) for v in cast(list[object], value)] if isinstance(value, list) else []
    )


class Unreadable(Exception):
    """The game would not answer; the message is safe to show."""


class Atlas:
    def __init__(
        self,
        read: Read,
        store: Path,
        clock: Callable[[], float] = time.time,
        pause_s: float = PAUSE_S,
    ) -> None:
        self.read = read
        self.store = store
        self.clock = clock
        self.pause_s = pause_s
        self.task: asyncio.Task[None] | None = None
        self.error: str | None = None
        self.listing: Row = {}
        self.details: dict[str, Row] = {}
        try:
            saved = _row(json.loads(store.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            saved = {}
        self.listing = _row(saved.get("listing"))
        self.details = {k: _row(v) for k, v in _row(saved.get("details")).items()}

    def status(self) -> Row:
        systems = [
            {**system, "details": self.details.get(str(system.get("id")))}
            for system in _rows(self.listing.get("systems"))
        ]
        return {
            "reading": self.task is not None and not self.task.done(),
            "error": self.error,
            "here": self.listing.get("here"),
            "known": self.listing.get("known"),
            "read_at": self.listing.get("read_at"),
            "systems": systems,
        }

    def refresh(self) -> Row:
        if self.task is None or self.task.done():
            self.error = None
            self.task = asyncio.create_task(self.collect())
        return self.status()

    async def stop(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _ask(self, name: str, arguments: Row) -> Row:
        await asyncio.sleep(self.pause_s)
        state = await self.read([(name, arguments)])
        reply = _row(_row(state.get("commands")).get(name))
        if not state.get("available") or not reply.get("ok"):
            raise Unreadable(str(state.get("reason") or reply.get("error") or name))
        return _row(reply.get("result"))

    async def collect(self) -> None:
        try:
            await self._list()
            await self._detail()
        except Unreadable as error:
            self.error = str(error)
        except Exception:  # noqa: BLE001 - shown in the viewer, never fatal
            self.error = "Atlas read failed."
        finally:
            self._save()

    async def _list(self) -> None:
        first = await self._ask("list_known_systems", {"limit": PAGE})
        total = int(cast(int, first.get("total_matching") or 0))
        found = {row.get("id"): row for row in _rows(first.get("systems"))}
        for query in QUERIES:
            if len(found) >= total:
                break
            page = await self._ask(
                "list_known_systems", {"limit": PAGE, "query": query}
            )
            found.update({row.get("id"): row for row in _rows(page.get("systems"))})
        here = _row(first.get("here"))
        if here and here.get("id") not in found:
            found[here.get("id")] = {
                **here,
                "distance_ly": 0,
                "stargate_jumps": 0,
                "visited": True,
            }
        self.listing = {
            "here": here,
            # The game's count includes the system you are in.
            "known": first.get("known_systems"),
            "read_at": self.clock(),
            "systems": list(found.values()),
        }

    async def _detail(self) -> None:
        here = _row(self.listing.get("here")).get("id")
        for system in _rows(self.listing.get("systems")):
            ident = system.get("id")
            if not (system.get("visited") or ident == here):
                continue
            old = self.details.get(str(ident))
            age = self.clock() - float(cast(float, old.get("read_at"))) if old else None
            if age is not None and age < STALE_S and ident != here:
                continue
            found = await self._ask("get_system_map", {"solar_system_id": ident})
            info = await self._ask("get_map_info", {"system": str(system.get("name"))})
            self.details[str(ident)] = {
                "potential": found.get("resource_potential"),
                "potential_label": found.get("resource_label"),
                "composition": {
                    str(part.get("category")): part.get("fraction")
                    for part in _rows(found.get("composition"))
                },
                "infestation": found.get("infestation_index"),
                "infestation_label": found.get("infestation_label"),
                "facts": _rows(info.get("body")),
                "read_at": self.clock(),
            }

    def _save(self) -> None:
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            self.store.write_text(
                json.dumps({"listing": self.listing, "details": self.details}),
                encoding="utf-8",
            )
        except OSError:
            self.error = self.error or "Could not save the atlas."
