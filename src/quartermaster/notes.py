"""The pilot's own notes and favorites per solar system. Never leaves this machine."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

from aiohttp import web

from .gateway import Gateway
from .protocol import Row

NOTE_LIMIT = 2000
MAX_SYSTEMS = 2000


class Notes:
    def __init__(self, store: Path) -> None:
        self.store = store
        self.systems: dict[str, Row] = {}
        # A file we cannot parse is left alone rather than overwritten.
        self.broken = False
        try:
            saved = cast(object, json.loads(store.read_text(encoding="utf-8")))
            if not isinstance(saved, dict):
                raise TypeError
            self.systems = {
                str(key): cast(Row, value)
                for key, value in cast(Row, saved).items()
                if isinstance(value, dict)
            }
        except FileNotFoundError:
            pass
        except (OSError, TypeError, ValueError):
            self.broken = True

    def update(self, body: Row) -> None:
        """Change one system; an entry with no note and no star is removed."""
        ident = body.get("id")
        if type(ident) is not int or ident <= 0:
            raise ValueError("a system id is required")
        if not body.keys() <= {"id", "name", "note", "favorite"}:
            raise ValueError("unknown field")
        key = str(ident)
        entry: Row = {
            "note": "",
            "favorite": False,
            "name": "",
            **self.systems.get(key, {}),
        }
        for field, limit in (("name", 80), ("note", NOTE_LIMIT)):
            if field in body:
                value = body[field]
                if not isinstance(value, str) or len(value) > limit:
                    raise ValueError(f"invalid {field}")
                entry[field] = value.strip()
        if "favorite" in body:
            if type(body["favorite"]) is not bool:
                raise ValueError("invalid favorite")
            entry["favorite"] = body["favorite"]

        systems = dict(self.systems)
        if entry["note"] or entry["favorite"]:
            if key not in systems and len(systems) >= MAX_SYSTEMS:
                raise ValueError("too many systems")
            systems[key] = entry
        else:
            systems.pop(key, None)
        self._save(systems)
        self.systems = systems

    def _save(self, systems: dict[str, Row]) -> None:
        if self.broken:
            raise OSError("The notes file is unreadable; fix or remove it.")
        self.store.parent.mkdir(parents=True, exist_ok=True)
        partial = self.store.with_name(self.store.name + ".tmp")
        partial.write_text(json.dumps(systems, ensure_ascii=False), encoding="utf-8")
        partial.replace(self.store)

    def status(self) -> Row:
        return {"notes": self.systems, "broken": self.broken}


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
    store: Path | None = None,
) -> Callable[[asyncio.Event], Awaitable[None]] | None:
    notes = Notes(store or Path.home() / ".quartermaster" / "notes.json")

    async def api(request: web.Request) -> web.Response:
        check_host(request)
        if request.method == "POST":
            if (
                request.query_string
                or request.headers.get("Origin") != f"{request.scheme}://{request.host}"
                or request.headers.get("X-Quartermaster") != "notes"
                or request.content_type != "application/json"
            ):
                raise web.HTTPForbidden()
            try:
                body = cast(object, await request.json())
                if not isinstance(body, dict):
                    raise TypeError
                notes.update(cast(Row, body))
            except (TypeError, ValueError):
                raise web.HTTPBadRequest() from None
            except OSError:
                raise web.HTTPInternalServerError() from None
        return web.json_response(notes.status(), headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/notes", api)
    app.router.add_post("/api/notes", api)
    return None
