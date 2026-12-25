"""Endpoints of the resource log."""

# pyright: basic

from collections.abc import Callable
from pathlib import Path

from aiohttp import web

from .errors import Failure
from .gateway import Gateway
from .protocol import Row, decode
from .resource_log import append_records, log_path, read_records, summarize_by_item


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
) -> None:
    async def location_log(request: web.Request) -> web.Response:
        check_host(request)
        home = Path.home() / ".quartermaster"
        limit = 200
        try:
            limit = int(request.query.get("limit") or "200")
        except ValueError:
            limit = 200
        limit = max(1, min(1000, limit))
        records = read_records(home, limit=limit)
        summary = summarize_by_item(records)
        q = (request.query.get("q") or "").strip().lower()
        if q:
            summary = [
                r
                for r in summary
                if q in str(r.get("type_name", "")).lower()
                or q in str(r.get("name", "")).lower()
            ]
            records = [
                r
                for r in records
                if q in str(r.get("type_name", "")).lower()
                or q in str(r.get("name", "")).lower()
            ]
        return web.json_response(
            {
                "records": records[-limit:],
                "summary": summary[:200],
                "path": str(log_path(home)),
            },
            headers={"Cache-Control": "no-store"},
        )

    def _normalize_location_rows(
        rows: object, default_source: str = "manual"
    ) -> list[Row]:
        if not isinstance(rows, list):
            raise web.HTTPBadRequest()
        clean: list[Row] = []
        for item in rows[:500]:
            if not isinstance(item, dict):
                continue
            clean.append(
                {
                    "system": item.get("system"),
                    "location": item.get("location"),
                    "type_id": item.get("type_id"),
                    "type_name": item.get("type_name") or item.get("name"),
                    "group": item.get("group"),
                    "distance_m": item.get("distance_m") or item.get("distance"),
                    "source": item.get("source") or default_source,
                    "note": item.get("note"),
                }
            )
        return clean

    async def location_log_record(request: web.Request) -> web.Response:
        check_host(request)
        if (
            request.headers.get("Origin") != f"{request.scheme}://{request.host}"
            or request.headers.get("X-Quartermaster") != "location-log"
            or request.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        try:
            body = decode(await request.read())
        except (Failure, ValueError, RecursionError):
            raise web.HTTPBadRequest() from None
        clean = _normalize_location_rows(body.get("rows"), default_source="manual")
        home = Path.home() / ".quartermaster"
        n = append_records(home, clean)
        return web.json_response(
            {"ok": True, "added": n}, headers={"Cache-Control": "no-store"}
        )

    async def location_log_auto(request: web.Request) -> web.Response:
        check_host(request)
        if (
            request.headers.get("Origin") != f"{request.scheme}://{request.host}"
            or request.headers.get("X-Quartermaster") != "location-log"
            or request.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        try:
            body = decode(await request.read())
        except (Failure, ValueError, RecursionError):
            raise web.HTTPBadRequest() from None
        given = body.get("source")
        source = given if isinstance(given, str) else "auto"
        clean = _normalize_location_rows(body.get("rows"), default_source=source)
        home = Path.home() / ".quartermaster"
        n = append_records(home, clean)
        return web.json_response(
            {"ok": True, "added": n, "source": source},
            headers={"Cache-Control": "no-store"},
        )

    app.router.add_get("/api/location-log", location_log)
    app.router.add_post("/api/location-log/record", location_log_record)
    app.router.add_post("/api/location-log/auto", location_log_auto)
