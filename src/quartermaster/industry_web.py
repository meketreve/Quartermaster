"""Industry endpoints: facilities, recipes, plans and actions."""

# pyright: basic

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from time import monotonic
from typing import cast

from aiohttp import web

from .errors import Failure
from .gateway import Gateway
from .industry_plan import (
    cargo_index,
    find_recipe,
    plan_recipe,
    plan_stock,
    recipe_index,
)
from .protocol import Row, decode
from .resource_log import read_records


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
) -> Callable[[], Awaitable[Row]]:
    _industry_cache: dict[str, object] = {"data": None, "ts": 0.0, "task": None}

    async def _refresh_industry() -> None:
        try:
            result = await service.read_commands(
                [("list_industry", {}), ("list_cargo", {})]
            )
            _industry_cache["data"] = result
            _industry_cache["ts"] = monotonic()
        except asyncio.CancelledError:
            raise
        except Exception:
            # Never keep presenting an old reading as the current one.
            _industry_cache["data"] = {
                "available": False,
                "reason": "Game connection unavailable.",
                "commands": {},
            }
            _industry_cache["ts"] = monotonic()

    async def state() -> Row:
        """Facilities and cargo, at most a second old when the game answers."""
        data = _industry_cache.get("data")
        age = monotonic() - float(cast(float, _industry_cache.get("ts")) or 0.0)
        task = _industry_cache.get("task")
        refreshing = isinstance(task, asyncio.Task) and not task.done()
        if age > 1.0 and not refreshing:
            task = asyncio.create_task(_refresh_industry())
            _industry_cache["task"] = task
            if data is None:
                try:
                    await asyncio.shield(task)
                except Exception:
                    pass
                data = _industry_cache.get("data")
        elif data is None and refreshing and isinstance(task, asyncio.Task):
            try:
                await asyncio.shield(task)
            except Exception:
                pass
            data = _industry_cache.get("data")
        if data is None:
            data = {"available": False, "reason": "loading", "commands": {}}
        return cast(Row, data)

    async def industry(request: web.Request) -> web.Response:
        check_host(request)
        return web.json_response(await state(), headers={"Cache-Control": "no-store"})

    def _industry_args(body: Row, command: str) -> Row:
        # Strict allowlist: only the args each command needs.
        module_id = body.get("module_id")
        if command in {
            "collect_output",
            "pause_job",
            "resume_job",
            "select_industry_module",
        }:
            if (
                type(module_id) is not int
                or module_id <= 0
                or body.keys() != {"command", "module_id", "confirm"}
            ):
                raise web.HTTPBadRequest()
            return {"module_id": module_id}
        if command == "stop_job":
            allowed = {"command", "module_id", "now", "confirm"}
            if (
                type(module_id) is not int
                or module_id <= 0
                or not body.keys() <= allowed
                or not {"command", "module_id", "confirm"} <= body.keys()
            ):
                raise web.HTTPBadRequest()
            args: Row = {"module_id": module_id}
            if "now" in body:
                if type(body["now"]) is not bool:
                    raise web.HTTPBadRequest()
                args["now"] = body["now"]
            return args
        if command == "start_job":
            recipe_id = body.get("recipe_id")
            runs = body.get("runs", 1)
            item_ids = body.get("item_ids")
            allowed = {
                "command",
                "module_id",
                "recipe_id",
                "runs",
                "item_ids",
                "confirm",
            }
            if (
                type(module_id) is not int
                or module_id <= 0
                or type(recipe_id) is not int
                or recipe_id <= 0
                or type(runs) is not int
                or not 1 <= runs <= 50
                or not body.keys() <= allowed
                or not {"command", "module_id", "recipe_id", "confirm"} <= body.keys()
            ):
                raise web.HTTPBadRequest()
            args = {"module_id": module_id, "recipe_id": recipe_id, "runs": runs}
            if item_ids is not None:
                if not isinstance(item_ids, list):
                    raise web.HTTPBadRequest()
                raw_items = cast(list[object], item_ids)
                ids: list[int] = []
                for i in raw_items:
                    if isinstance(i, int) and not isinstance(i, bool) and i > 0:
                        ids.append(i)
                if len(ids) != len(raw_items):
                    raise web.HTTPBadRequest()
                args["item_ids"] = ids
            return args
        if command == "jettison_industry_items":
            if (
                type(module_id) is not int
                or module_id <= 0
                or body.keys() != {"command", "module_id", "confirm"}
            ):
                raise web.HTTPBadRequest()
            return {"module_id": module_id}
        raise web.HTTPBadRequest()

    async def industry_action(request: web.Request) -> web.Response:
        check_host(request)
        if (
            request.headers.get("Origin") != f"{request.scheme}://{request.host}"
            or request.headers.get("X-Quartermaster") != "industry"
            or request.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        try:
            body = decode(await request.read())
        except (Failure, ValueError, RecursionError):
            raise web.HTTPBadRequest() from None
        command = body.get("command")
        if command not in {
            "collect_output",
            "start_job",
            "pause_job",
            "resume_job",
            "stop_job",
            "select_industry_module",
            "jettison_industry_items",
        }:
            raise web.HTTPBadRequest()
        if body.get("confirm") is not True:
            raise web.HTTPBadRequest()
        args = _industry_args(body, command)
        result = await service.run_command(command, args)
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    held: dict[int, dict[str, object]] | None = None

    def _recipes_cache() -> dict[int, dict[str, object]]:
        nonlocal held
        if held is not None:
            return held
        cache: dict[int, dict[str, object]] = {}
        disk = Path.home() / ".quartermaster" / "recipes-cache.json"
        try:
            if disk.exists():
                raw = json.loads(disk.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if isinstance(v, dict) and isinstance(v.get("recipes"), list):
                            try:
                                cache[int(k)] = {
                                    "ts": float(v.get("ts") or 0),
                                    "recipes": v.get("recipes"),
                                }
                            except (ValueError, TypeError):
                                continue
        except (OSError, ValueError, json.JSONDecodeError):
            cache = {}
        held = cache
        return cache

    def _recipes_cache_save(cache: dict[int, dict[str, object]]) -> None:
        try:
            disk = Path.home() / ".quartermaster" / "recipes-cache.json"
            disk.parent.mkdir(parents=True, exist_ok=True)
            serial = {
                str(k): {"ts": v.get("ts", 0), "recipes": v.get("recipes", [])}
                for k, v in cache.items()
                if isinstance(v, dict)
            }
            disk.write_text(
                json.dumps(serial, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
        except OSError:
            pass

    async def industry_recipes(request: web.Request) -> web.Response:
        check_host(request)
        raw = request.query.get("module_id")
        try:
            module_id = int(raw) if raw is not None else 0
        except ValueError:
            raise web.HTTPBadRequest() from None
        if module_id <= 0:
            raise web.HTTPBadRequest()

        fresh = request.query.get("fresh") == "1"
        cache = _recipes_cache()
        entry = cache.get(module_id)
        if (
            not fresh
            and isinstance(entry, dict)
            and (time.time() - float(cast(float, entry.get("ts", 0)))) < 300.0
            and isinstance(entry.get("recipes"), list)
        ):
            cached = {
                "available": True,
                "reason": None,
                "commands": {
                    "list_recipes": {
                        "ok": True,
                        "result": {
                            "module_id": module_id,
                            "recipes": entry.get("recipes"),
                        },
                    }
                },
            }
            return web.json_response(cached, headers={"Cache-Control": "no-store"})

        result = await service.read_commands(
            [("list_recipes", {"module_id": module_id})]
        )
        rr = _obj(_obj(result.get("commands")).get("list_recipes"))
        recs = _arr(_obj(rr.get("result")).get("recipes"))
        if rr.get("ok") and isinstance(recs, list):
            cache[module_id] = {
                "ts": time.time(),
                "recipes": [
                    cast(Row, dict(_obj(x))) for x in recs if isinstance(x, dict)
                ],
            }
            _recipes_cache_save(cache)
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    def _obj(v: object) -> dict[str, object]:
        return cast(dict[str, object], v) if isinstance(v, dict) else {}

    def _arr(v: object) -> list[object]:
        return cast(list[object], v) if isinstance(v, list) else []

    async def _collect_recipes(
        state: dict[str, object], module_id: int | None = None
    ) -> list[Row]:
        recipes: list[Row] = []
        cmds = _obj(state.get("commands"))
        modules = _arr(
            _obj(_obj(cmds.get("list_industry")).get("result")).get("modules")
        )
        targets: list[tuple[int, str | None]] = []
        if module_id is not None:
            targets = [(module_id, None)]
        else:
            for m in modules:
                md = _obj(m)
                mid = md.get("module_id")
                if isinstance(mid, int) and not isinstance(mid, bool):
                    name = md.get("name")
                    targets.append((mid, name if isinstance(name, str) else None))
        if not targets:
            return recipes

        cache = _recipes_cache()
        ttl = 300.0  # 5 min

        to_fetch: list[int] = []
        for mid, _ in targets:
            entry = cache.get(mid)
            if (
                isinstance(entry, dict)
                and (time.time() - float(cast(float, entry.get("ts", 0)))) < ttl
                and isinstance(entry.get("recipes"), list)
            ):
                continue
            to_fetch.append(mid)

        if to_fetch:
            got = cast(
                dict[str, object],
                await service.read_recipes_for_modules(to_fetch),
            )
            mods_map = _obj(got.get("modules"))
            for mid in to_fetch:
                rr = _obj(mods_map.get(str(mid)))
                recs = _arr(_obj(rr.get("result")).get("recipes"))
                if rr.get("ok") and isinstance(recs, list):
                    cache[mid] = {
                        "ts": time.time(),
                        "recipes": [
                            cast(Row, dict(_obj(x)))
                            for x in recs
                            if isinstance(x, dict)
                        ],
                    }
            # persist disk cache (best-effort)
            try:
                disk = Path.home() / ".quartermaster" / "recipes-cache.json"
                disk.parent.mkdir(parents=True, exist_ok=True)
                serial = {
                    str(k): {"ts": v.get("ts", 0), "recipes": v.get("recipes", [])}
                    for k, v in cache.items()
                    if isinstance(v, dict)
                }
                disk.write_text(
                    json.dumps(serial, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8",
                )
            except OSError:
                pass

        for mid, mname in targets:
            entry = cache.get(mid)
            recs = entry.get("recipes") if isinstance(entry, dict) else None
            if not isinstance(recs, list):
                # fallback single fetch
                r = cast(
                    dict[str, object],
                    await service.read_commands([("list_recipes", {"module_id": mid})]),
                )
                recs = _arr(
                    _obj(
                        _obj(_obj(r.get("commands")).get("list_recipes")).get("result")
                    ).get("recipes")
                )
                if isinstance(recs, list):
                    cache[mid] = {
                        "ts": monotonic(),
                        "recipes": [
                            cast(Row, dict(_obj(x)))
                            for x in recs
                            if isinstance(x, dict)
                        ],
                    }
                    recs = cache[mid]["recipes"]
                else:
                    recs = []
            for rec in cast(list[object], recs):
                rd = _obj(rec)
                if not rd:
                    continue
                rec2 = cast(Row, dict(rd))
                rec2.setdefault("facility", {"module_id": mid, "name": mname})
                recipes.append(rec2)
        return recipes

    async def industry_plan(request: web.Request) -> web.Response:
        check_host(request)
        target = (request.query.get("target") or "").strip()
        try:
            runs = int(request.query.get("runs") or "1")
        except ValueError:
            runs = 1
        runs = max(1, min(200, runs))
        module_raw = request.query.get("module_id")
        state = cast(
            dict[str, object],
            await service.read_commands([("list_industry", {}), ("list_cargo", {})]),
        )
        cmds = _obj(state.get("commands"))
        cargo_items = _arr(
            _obj(_obj(cmds.get("list_cargo")).get("result")).get("items")
        )
        module_id: int | None = None
        if module_raw:
            try:
                module_id = int(module_raw)
            except ValueError:
                module_id = None
        recipes = await _collect_recipes(state, module_id)
        plan: Row | None = None
        note: str | None = None
        if target:
            recipe = find_recipe(recipes, target)
            if recipe is None:
                note = f"No recipe found for '{target}'."
            else:
                have = cargo_index(
                    [cast(Row, c) for c in cargo_items if isinstance(c, dict)]
                )
                plan = plan_recipe(recipe, runs, have, recipe_index(recipes), depth=2)
        return web.json_response(
            {
                "available": True,
                "target": target,
                "runs": runs,
                "plan": plan,
                "note": note,
                "recipes_count": len(recipes),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def industry_stock(request: web.Request) -> web.Response:
        check_host(request)
        target = (request.query.get("target") or "").strip()
        try:
            keep = int(request.query.get("keep") or "1")
        except ValueError:
            keep = 1
        keep = max(1, min(9999, keep))
        if not target:
            raise web.HTTPBadRequest()
        state = cast(
            dict[str, object],
            await service.read_commands([("list_industry", {}), ("list_cargo", {})]),
        )
        cmds = _obj(state.get("commands"))
        cargo_items = [
            cast(Row, c)
            for c in _arr(_obj(_obj(cmds.get("list_cargo")).get("result")).get("items"))
            if isinstance(c, dict)
        ]
        modules_raw = [
            cast(Row, m)
            for m in _arr(
                _obj(_obj(cmds.get("list_industry")).get("result")).get("modules")
            )
            if isinstance(m, dict)
        ]
        recipes = await _collect_recipes(state, None)
        stock = plan_stock(target, keep, cargo_items, modules_raw, recipes)

        # Enrich missing/steps with "where seen" from local resource log (no secrets).
        home = Path.home() / ".quartermaster"
        seen_records = read_records(home, limit=500)
        by_name: dict[str, list[Row]] = {}
        for rec in seen_records:
            name_key = str(rec.get("type_name") or rec.get("name") or "").lower()
            if not name_key:
                continue
            by_name.setdefault(name_key, []).append(rec)

        def where(name: object) -> list[Row] | None:
            name_key = str(name or "").lower()
            rows = by_name.get(name_key)
            if not rows:
                return None
            rows_sorted = sorted(rows, key=lambda r: str(r.get("ts", "")), reverse=True)
            out: list[Row] = []
            seen_locs: set[str] = set()
            for r in rows_sorted:
                loc_key = f"{str(r.get('system') or '').lower()}|{str(r.get('location') or '').lower()}"
                if loc_key in seen_locs:
                    continue
                seen_locs.add(loc_key)
                out.append(
                    {
                        "location": r.get("location"),
                        "system": r.get("system"),
                        "ts": r.get("ts"),
                        "distance_m": r.get("distance_m"),
                    }
                )
                if len(out) >= 3:
                    break
            return out or None

        def set_where(target: object, name: object) -> None:
            if not isinstance(target, dict):
                return
            ws = where(name)
            if not ws:
                return
            td = cast(dict[str, object], target)
            td["where_seen_list"] = ws[:3]
            td["where_seen"] = ws[0]  # compat (primeiro)

        plan = stock.get("plan") if isinstance(stock.get("plan"), dict) else None
        if isinstance(plan, dict):
            for m in _arr(plan.get("missing")):
                set_where(m, _obj(m).get("name"))
            for inp in _arr(plan.get("inputs")):
                set_where(inp, _obj(inp).get("name"))
        for step in _arr(stock.get("steps")):
            for m in _arr(_obj(step).get("missing")):
                set_where(m, _obj(m).get("name"))
        return web.json_response(
            {"available": True, "stock": stock}, headers={"Cache-Control": "no-store"}
        )

    app.router.add_get("/api/industry", industry)
    app.router.add_get("/api/industry/recipes", industry_recipes)
    app.router.add_get("/api/industry/plan", industry_plan)
    app.router.add_get("/api/industry/stock", industry_stock)
    app.router.add_post("/api/industry/action", industry_action)
    return state
