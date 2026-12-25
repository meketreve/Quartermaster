"""Sites of the current system, and the asteroid types seen at each one.

The map lists the sites but not their rocks: those are only readable while loaded
around the ship, so what is seen there is remembered. Never leaves this machine.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from aiohttp import web

from .gateway import Gateway
from .protocol import Row

INTERVAL = 30.0
NEARBY_M = 1_000_000.0


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[Row]:
    if not isinstance(value, list):
        return []
    return [_row(item) for item in cast("list[object]", value)]


def belts(celestials: list[Row]) -> list[Row]:
    """Sites grouped under the cluster the map lists them after."""
    groups: list[Row] = []
    for row in celestials:
        if row.get("kind") == "asteroid_belt_cluster":
            groups.append({"name": str(row.get("name") or ""), "sites": []})
        elif row.get("kind") == "site":
            if not groups:
                groups.append({"name": "", "sites": []})
            cast("list[Row]", groups[-1]["sites"]).append(
                {"id": str(row.get("item_id")), "name": str(row.get("name") or "")}
            )
    return groups


def current_site(groups: list[Row], objects: list[Row]) -> str | None:
    """The site's own object in space carries the same item id as on the map."""
    known = {str(s["id"]) for g in groups for s in cast("list[Row]", g["sites"])}
    here = [o for o in objects if str(o.get("item_id")) in known]
    if not here:
        return None
    nearest = min(here, key=lambda o: float(cast(float, o.get("distance") or 0)))
    return str(nearest.get("item_id"))


def asteroids(objects: list[Row]) -> Counter[str]:
    rocks = {
        str(o.get("ball_id")): str(o.get("type_name"))
        for o in objects
        if o.get("group_name") == "Asteroid" and o.get("type_name")
    }
    return Counter(rocks.values())


class Sites:
    def __init__(self, service: Gateway, store: Path) -> None:
        self.service = service
        self.store = store
        self.seen: dict[str, Row] = {}
        self.broken = False
        self.wanted = asyncio.Event()
        self.lock = asyncio.Lock()
        try:
            saved = cast(object, json.loads(store.read_text(encoding="utf-8")))
            if not isinstance(saved, dict):
                raise TypeError
            self.seen = {k: _row(v) for k, v in cast(Row, saved).items()}
        except FileNotFoundError:
            pass
        except (OSError, TypeError, ValueError):
            # A file we cannot parse is left alone rather than overwritten.
            self.broken = True

    def remember(self, site: str, rocks: Counter[str]) -> None:
        """Keep the most of each type ever seen: rocks resolve late and get mined."""
        if not rocks:
            return
        old = _row(self.seen.get(site, {}).get("asteroids"))
        merged = {
            name: max(rocks.get(name, 0), int(cast(int, old.get(name, 0))))
            for name in sorted(set(rocks) | set(old))
        }
        self.seen[site] = {
            "asteroids": merged,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        if self.broken:
            return
        with contextlib.suppress(OSError):
            self.store.parent.mkdir(parents=True, exist_ok=True)
            partial = self.store.with_name(self.store.name + ".tmp")
            partial.write_text(json.dumps(self.seen), encoding="utf-8")
            partial.replace(self.store)

    async def read(self) -> Row:
        async with self.lock:
            state = await self.service.read_commands(
                [
                    ("get_map_info", {}),
                    ("list_nearby", {"distance": NEARBY_M}),
                    ("list_overview", {"limit": 500}),
                ]
            )
            commands = _row(state.get("commands"))

            def result(name: str) -> Row:
                return _row(_row(commands.get(name)).get("result"))

            system = result("get_map_info")
            groups = belts(_rows(system.get("celestials")))
            objects = _rows(result("list_nearby").get("objects")) + _rows(
                result("list_overview").get("objects")
            )
            here = current_site(groups, objects)
            if here:
                self.remember(here, asteroids(objects))
            for group in groups:
                for site in cast("list[Row]", group["sites"]):
                    site.update(self.seen.get(str(site["id"]), {}))
                    site["here"] = site["id"] == here
            return {
                "available": bool(system),
                "reason": None if system else state.get("reason") or "No map data.",
                "system": system.get("title"),
                "belts": groups,
                "broken": self.broken,
            }

    async def run(self, closing: asyncio.Event) -> None:
        """Once the list has been asked for, keep learning as the pilot travels."""
        waits = [asyncio.ensure_future(e.wait()) for e in (self.wanted, closing)]
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for wait in waits:
                wait.cancel()
        while not closing.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(closing.wait(), INTERVAL)
            if not closing.is_set():
                # One failed reading must not end the recorder.
                with contextlib.suppress(Exception):
                    await self.read()


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
    store: Path | None = None,
) -> Callable[[asyncio.Event], Awaitable[None]]:
    sites = Sites(service, store or Path.home() / ".quartermaster" / "sites.json")

    async def api(request: web.Request) -> web.Response:
        check_host(request)
        sites.wanted.set()
        body = await sites.read()
        return web.json_response(body, headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/sites", api)
    return sites.run
