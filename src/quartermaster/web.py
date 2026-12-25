"""Every feature, plugged into the host's web server."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

from aiohttp import web

from . import (
    around,
    events,
    guide,
    industry_web,
    log_web,
    modules_web,
    notes,
    ops,
    records,
    sites,
    tracked,
)
from .atlas import Atlas
from .automation import Automation, Ports
from .errors import Failure
from .gateway import Gateway
from .protocol import Row, decode

Runner = Callable[[asyncio.Event], Awaitable[None]]


def same_origin(request: web.Request, action: str) -> bool:
    return (
        request.headers.get("Origin") == f"{request.scheme}://{request.host}"
        and request.headers.get("X-Quartermaster") == action
    )


class Features:
    """Routes at construction, background work between `start` and `stop`."""

    def __init__(
        self,
        app: web.Application,
        service: Gateway,
        check_host: Callable[[web.Request], None],
    ) -> None:
        self.app = app
        self.service = service
        self.check_host = check_host
        self.tasks: list[asyncio.Future[None]] = []
        home = Path.home() / ".quartermaster"  # looked up here so tests stay apart
        self.automation = Automation(
            Ports(service.read_commands, self._act),
            home / "automation.json",
        )
        self.atlas = Atlas(service.read_commands, home / "atlas.json")
        self._following = False
        runners: list[Runner | None] = [self.automation.run]
        for part in (ops, log_web, modules_web, notes, around):
            part.register(app, service, check_host)
        industry = industry_web.register(app, service, check_host)
        runners.append(
            tracked.register(
                app, service, check_host, industry, home / "tracked-recipes.json"
            )
        )
        for part in (events, records, sites, guide):
            runners.append(part.register(app, service, check_host))
        warnings = guide.Warnings(
            service.read_commands,
            guide.drawer(service),
            self.automation.pointed,
            self.automation.tell_lines,
        )
        runners.append(warnings.run)
        self._runners = [runner for runner in runners if runner]
        self._follow_events()
        app.router.add_get("/api/atlas", self._atlas)
        app.router.add_post("/api/atlas", self._atlas)
        app.router.add_get("/api/automation", self._automation)
        app.router.add_post("/api/automation", self._automation)

    def start(self, closing: asyncio.Event) -> None:
        self.tasks = [asyncio.ensure_future(run(closing)) for run in self._runners]

    async def stop(self) -> None:
        """Call once `closing` is set."""
        await asyncio.gather(*self.tasks)
        await self.atlas.stop()

    async def _act(self, command: str, arguments: Row, scope: str) -> dict[str, object]:
        return await self.service.run_command_scoped(command, arguments, scope=scope)

    def _on_event(self, event: Row) -> None:
        if event["event"] == "industry_job_ready":
            self.automation.job_ready()

    def _follow_events(self) -> None:
        """Take the event connection only once something waits for a job."""
        if not self._following and self.automation.makes():
            events.add_listener(self.app, self._on_event)
            self._following = True

    async def _atlas(self, request: web.Request) -> web.Response:
        self.check_host(request)
        if request.method == "GET":
            status = self.atlas.status()
        elif same_origin(request, "atlas"):
            status = self.atlas.refresh()
        else:
            raise web.HTTPForbidden()
        return web.json_response(status, headers={"Cache-Control": "no-store"})

    async def _automation(self, request: web.Request) -> web.Response:
        self.check_host(request)
        if request.method == "GET":
            status = self.automation.status()
        else:
            if (
                not same_origin(request, "automation")
                or request.content_type != "application/json"
            ):
                raise web.HTTPForbidden()
            try:
                status = await self.automation.configure(decode(await request.read()))
                self._follow_events()
            except (Failure, ValueError, RecursionError):
                raise web.HTTPBadRequest() from None
        return web.json_response(status, headers={"Cache-Control": "no-store"})
