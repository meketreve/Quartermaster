"""Endpoints of the ship's modules."""

from collections.abc import Callable

from aiohttp import web

from .errors import Failure
from .gateway import Gateway
from .protocol import Row, decode


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
) -> None:
    async def modules_status(request: web.Request) -> web.Response:
        check_host(request)
        result = await service.read_commands_scoped(
            [("list_modules", {}), ("list_abilities", {})], scope="ship"
        )
        return web.json_response(
            {
                "available": result.get("available"),
                "reason": result.get("reason"),
                "commands": result.get("commands"),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def modules_action(request: web.Request) -> web.Response:
        check_host(request)
        if (
            request.headers.get("Origin") != f"{request.scheme}://{request.host}"
            or request.headers.get("X-Quartermaster") != "modules"
            or request.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        try:
            body = decode(await request.read())
        except (Failure, ValueError, RecursionError):
            raise web.HTTPBadRequest() from None
        command = body.get("command")
        if command not in {
            "set_module_online",
            "activate_module",
            "deactivate_module",
            "repair_module",
        }:
            raise web.HTTPBadRequest()
        if body.get("confirm") is not True:
            raise web.HTTPBadRequest()
        module_id = body.get("module_id")
        if type(module_id) is not int or module_id <= 0:
            raise web.HTTPBadRequest()
        args: Row = {"module_id": module_id}
        if command == "set_module_online":
            online = body.get("online", True)
            if type(online) is not bool:
                raise web.HTTPBadRequest()
            args["online"] = online
        result = await service.run_command_scoped(
            command,
            args,
            scope="ship",
            readback=[("list_modules", {}), ("list_abilities", {})],
        )
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/modules", modules_status)
    app.router.add_post("/api/modules/action", modules_action)
