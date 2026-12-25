"""What is around the ship, for the resource log. Read only when asked."""

from collections.abc import Callable
from typing import cast

from aiohttp import web

from .gateway import Gateway
from .protocol import Row

LIMIT = 200


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def surroundings(state: Row) -> Row:
    commands = _row(state.get("commands"))
    seen = _row(commands.get("list_overview"))
    place = _row(_row(commands.get("get_map_info")).get("result"))
    objects = _row(seen.get("result")).get("objects")
    listed = cast("list[object]", objects) if isinstance(objects, list) else []
    return {
        "read": bool(seen.get("ok")),
        "system": place.get("title"),
        "contacts": [
            {
                "type_id": contact.get("type_id"),
                "type_name": contact.get("type_name"),
                "group": contact.get("group_name"),
                "distance_m": contact.get("distance"),
            }
            for contact in map(_row, listed[:LIMIT])
        ],
    }


def register(
    app: web.Application, service: Gateway, check_host: Callable[[web.Request], None]
) -> None:
    async def around(request: web.Request) -> web.Response:
        check_host(request)
        state = await service.read_commands(
            [("list_overview", {"limit": LIMIT}), ("get_map_info", {})]
        )
        return web.json_response(
            surroundings(state), headers={"Cache-Control": "no-store"}
        )

    app.router.add_get("/api/around", around)
