"""Schemas the pilot tracks in the game, and what it takes to make them.

No game command reports the "track" mark. The client saves it with the
character's settings, a moment after it changes, and that file is only read.
Recipes are slow for the game to list and do not change, so each facility is
read once and kept on disk; what is on board is counted from the live cargo.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import cast

from aiohttp import web

from .clientsettings import settings
from .gateway import Gateway
from .industry_plan import countable
from .protocol import Row
from .resource_log import read_records, summarize_by_item

RETRY_S = 300.0  # before asking again for a recipe no facility listed
DEPTH = 6


def _rows(value: object) -> list[Row]:
    rows = cast(list[object], value) if isinstance(value, list) else []
    return [cast(Row, r) for r in rows if isinstance(r, dict)]


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def _num(value: object) -> float:
    return float(value) if type(value) in (int, float) else 0.0  # type: ignore[arg-type]


# What the client saved


def settings_file(character: str, root: Path | None = None) -> Path | None:
    """The settings this character saved last, over every server and profile."""
    if root is None:
        if not (local := os.environ.get("LOCALAPPDATA")):
            return None
        root = Path(local) / "CCP" / "EVE"
    if not character.isdecimal():
        return None
    found = root.glob(f"*eve_frontier*/settings_*/core_char_{character}.dat")
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def tracked_ids(data: bytes) -> dict[str, list[int]]:
    """Tracked recipe and blueprint IDs, in the order the pilot marked them."""
    names = {"tracked_recipe_ids": "recipes", "tracked_blueprint_ids": "blueprints"}
    found: dict[str, list[int]] = {"recipes": [], "blueprints": []}
    for setting in settings(data):
        if key := names.get(setting.name):
            found[key] = [int(n) for n in re.findall(r"\d+", setting.value)]
    return found


# What it takes


def _types(entry: Row) -> list[int]:
    kinds = [entry.get("type_id")]
    kinds += [q.get("type_id") for q in _rows(entry.get("qualifying_types"))]
    return [k for k in kinds if type(k) is int]


def mark_picks(recipes: list[Row], stock: dict[int, float]) -> None:
    """Note which material the game counted where several would do.

    It is not always the one there is most of, and the listing gives only the
    amount, so the type is recognized by it.
    """
    for recipe in recipes:
        for entry in _rows(recipe.get("inputs_per_run")):
            have = _num(entry.get("you_have"))
            if entry.get("type_id") or not have:
                continue
            for kind in _types(entry):
                if abs(stock.get(kind, 0.0) - have) < 0.5:
                    entry["picked"] = kind
                    break


def expand(
    recipe: Row,
    runs: int,
    stock: dict[int, float],
    recipes: list[Row],
    seen: frozenset[int] = frozenset(),
) -> Row:
    """Inputs of a recipe, each held, makeable on board or missing.

    Takes what it uses out of `stock`, so no material is counted twice.
    """
    seen = seen | {cast(int, recipe["recipe_id"])}
    needs: list[Row] = []
    for entry in _rows(recipe.get("inputs_per_run")):
        kinds = _types(entry)
        need = _num(entry.get("per_run")) * runs
        pick = cast("int | None", entry.get("picked"))
        if pick is None or stock.get(pick, 0.0) < need:
            pick = max(kinds, key=lambda k: stock.get(k, 0.0), default=None)
        have = stock.get(pick, 0.0) if pick is not None else 0.0
        if pick is not None:
            stock[pick] = max(0.0, have - need)
        name = entry.get("name")
        needs.append(
            {
                "name": name,
                "unit": entry.get("unit"),
                "need": need,
                "have": have,
                "short": max(0.0, need - have),
                "state": "have" if have >= need else "missing",
                "types": kinds,
            }
        )
    # Everything on hand is taken first: making one input must not eat another.
    for entry in needs:
        kinds = cast(list[int], entry.pop("types"))
        if entry["state"] == "have":
            continue
        partial: Row | None = None
        for source in recipes if len(seen) < DEPTH else []:
            made = sum(
                _num(o.get("per_run"))
                for o in _rows(source.get("outputs_per_run"))
                if o.get("type_id") in kinds
            )
            if not made or source.get("recipe_id") in seen:
                continue
            left = dict(stock)
            times = math.ceil(_num(entry["short"]) / made - 1e-9)
            plan = expand(source, times, left, recipes, seen)
            if plan["ready"]:
                entry["state"], entry["make"] = "make", plan
                stock.clear()
                stock.update(left)
                break
            # Ore that is not here says less than the material that is missing.
            if source.get("kind") == "print":
                partial = partial or plan
        else:
            if partial:
                entry["make"] = partial
    return {
        "recipe_id": recipe["recipe_id"],
        "name": product(recipe).get("name") or recipe.get("name"),
        "facility": recipe.get("facility"),
        "kind": recipe.get("kind"),
        "runs": runs,
        "makes": _num(product(recipe).get("per_run")) * runs,
        "seconds": _num(recipe.get("run_seconds")) * runs,
        "inputs": needs,
        "ready": all(n["state"] != "missing" for n in needs),
    }


def product(recipe: Row) -> Row:
    outputs = _rows(recipe.get("outputs_per_run"))
    return outputs[0] if outputs else {}


def steps(plan: Row) -> list[Row]:
    """Jobs in the order they can run, one line for each recipe."""
    found: dict[object, Row] = {}

    def visit(node: Row) -> None:
        for entry in _rows(node.get("inputs")):
            if entry.get("make"):
                visit(_row(entry["make"]))
        line = found.setdefault(
            node["recipe_id"],
            {
                "name": node["name"],
                "facility": node["facility"],
                "runs": 0,
                "makes": 0.0,
                "seconds": 0.0,
            },
        )
        for key in ("runs", "makes", "seconds"):
            line[key] = _num(line[key]) + _num(node[key])

    visit(plan)
    return list(found.values())


def missing(plan: Row) -> list[Row]:
    """What has to be brought on board, added up by name."""
    found: dict[object, Row] = {}

    def visit(node: Row) -> None:
        for entry in _rows(node.get("inputs")):
            if entry["state"] != "missing":
                continue
            if entry.get("make"):
                visit(_row(entry["make"]))
                continue
            line = found.setdefault(
                entry["name"],
                {"name": entry["name"], "unit": entry["unit"], "short": 0.0},
            )
            line["short"] = _num(line["short"]) + _num(entry["short"])

    visit(plan)
    return list(found.values())


def describe(
    ident: int, quantity: int, recipes: list[Row], stock: dict[int, float]
) -> Row:
    """One tracked Schema as the panel shows it."""
    recipe = next((r for r in recipes if r.get("recipe_id") == ident), None)
    if recipe is None:
        return {"recipe_id": ident, "state": "unknown"}
    per_run = _num(product(recipe).get("per_run")) or 1.0
    plan = expand(recipe, math.ceil(quantity / per_run), dict(stock), recipes)
    needs = _rows(plan["inputs"])
    order = steps(plan)
    state = "missing"
    if plan["ready"]:
        state = "now" if all(n["state"] == "have" for n in needs) else "chain"
    return {
        "recipe_id": ident,
        "state": state,
        "name": plan["name"],
        "facility": plan["facility"],
        "quantity": quantity,
        "on_board": stock.get(cast(int, product(recipe).get("type_id")), 0.0),
        "inputs": [{k: v for k, v in n.items() if k != "make"} for n in needs],
        "steps": order if plan["ready"] else [],
        "seconds": sum(_num(s["seconds"]) for s in order) if plan["ready"] else None,
        "missing": missing(plan),
    }


class Tracked:
    def __init__(
        self,
        service: Gateway,
        industry: Callable[[], Awaitable[Row]],
        store: Path,
        root: Path | None = None,
    ) -> None:
        self.service = service
        self.industry = industry
        self.store = store
        self.root = root
        self.known: dict[str, list[Row]] = {}  # recipes by facility
        with contextlib.suppress(OSError, ValueError):
            saved = _row(json.loads(store.read_text(encoding="utf-8")))
            self.known = {k: _rows(v) for k, v in saved.items() if _rows(v)}
        self.reading: asyncio.Task[None] | None = None
        self.error: str | None = None
        self._tried: dict[object, float] = {}
        self._parsed: tuple[Path, float, dict[str, list[int]]] | None = None

    def marks(self) -> tuple[dict[str, list[int]], float] | None:
        """What is tracked and when the client saved it."""
        target = self.service.player
        path = settings_file(target.character_id, self.root) if target else None
        if path is None:
            return None
        saved = path.stat().st_mtime
        if self._parsed is None or self._parsed[:2] != (path, saved):
            self._parsed = (path, saved, tracked_ids(path.read_bytes()))
        return self._parsed[2], saved

    async def read(self, quantities: dict[int, int], fresh: bool = False) -> Row:
        try:
            marks = self.marks()
        except OSError:  # the client is writing it
            marks = None
        found: dict[str, list[int]] = marks[0] if marks else tracked_ids(b"")
        saved = marks[1] if marks else None
        reply: Row = {
            "available": True,
            "reason": None if marks else "no_settings",
            "saved_at": saved
            and datetime.fromtimestamp(saved).isoformat(timespec="seconds"),
            "blueprints": len(found["blueprints"]),
            "schemas": [],
            "makes": [],
        }
        ready = await self._look(set(found["recipes"]), fresh)
        if ready is None:
            return {**reply, "available": False, "reason": "unreadable"}
        recipes, stock = ready
        reply["reading"] = self.reading is not None
        reply["error"] = self.error
        reply["makes"] = sorted({str(product(r).get("name")) for r in recipes})
        reply["schemas"] = [
            self._describe(i, quantities.get(i, 1), recipes, stock)
            for i in found["recipes"]
        ]
        return reply

    async def plan(self, item: str, quantity: int) -> Row:
        """The same reading for an item the pilot names, tracked or not."""
        ready = await self._look(set(), False)
        if ready is None:
            return {"available": False, "reason": "unreadable", "schema": None}
        recipes, stock = ready
        wanted = item.strip().lower()
        made = {str(product(r).get("name")).lower(): r for r in recipes}
        recipe = made.get(wanted)
        return {
            "available": True,
            "reading": self.reading is not None,
            "schema": recipe
            and self._describe(
                cast(int, recipe["recipe_id"]), quantity, recipes, stock
            ),
        }

    async def _look(
        self, wanted: set[int], fresh: bool
    ) -> tuple[list[Row], dict[int, float]] | None:
        """Recipes of the facilities aboard, and what the cargo has for them."""
        commands = _row((await self.industry()).get("commands"))
        industry, cargo = (
            _row(commands.get(n)) for n in ("list_industry", "list_cargo")
        )
        if not industry.get("ok") or not cargo.get("ok"):
            return None
        modules = _rows(_row(industry.get("result")).get("modules"))
        stock = countable(_rows(_row(cargo.get("result")).get("items")))
        recipes = self._aboard(modules)
        unknown = wanted - {cast(int, r.get("recipe_id")) for r in recipes}
        self._learn(modules, unknown, stock, fresh)
        return recipes, stock

    def _describe(
        self, ident: int, quantity: int, recipes: list[Row], stock: dict[int, float]
    ) -> Row:
        schema = describe(ident, quantity, recipes, stock)
        if short := _rows(schema.get("missing")):
            seen = {
                str(r.get("type_name") or r.get("name")).lower(): r
                for r in summarize_by_item(read_records(self.store.parent, limit=500))
            }
            for line in short:
                if spot := seen.get(str(line["name"]).lower()):
                    line["seen"] = spot.get("location") or spot.get("system")
        return schema

    def _aboard(self, modules: list[Row]) -> list[Row]:
        return [
            {**recipe, "facility": module.get("name")}
            for module in modules
            for recipe in self.known.get(str(module.get("module_id")), [])
        ]

    def _learn(
        self,
        modules: list[Row],
        unknown: set[int],
        stock: dict[int, float],
        fresh: bool,
    ) -> None:
        """Start reading the facilities that could still explain a Schema."""
        if self.reading:
            return
        now = time.monotonic()
        due: list[int] = []
        for module in modules:
            ident = module.get("module_id")
            if type(ident) is not int:
                continue
            wanted = fresh or unknown or str(ident) not in self.known
            if wanted and (fresh or now - self._tried.get(ident, -math.inf) >= RETRY_S):
                self._tried[ident] = now
                due.append(ident)
        if due:
            self.reading = asyncio.create_task(self._read_recipes(due, stock))

    async def _read_recipes(self, modules: list[int], stock: dict[int, float]) -> None:
        self.error = None
        try:
            for ident in modules:
                # The connection the automations use for slow reads.
                state = await self.service.read_commands_scoped(
                    [("list_recipes", {"module_id": ident})], "industry"
                )
                reply = _row(_row(state.get("commands")).get("list_recipes"))
                recipes = _rows(_row(reply.get("result")).get("recipes"))
                if not reply.get("ok"):
                    self.error = str(reply.get("error") or state.get("reason"))
                    continue
                mark_picks(recipes, stock)
                self.known[str(ident)] = recipes
            with contextlib.suppress(OSError):
                self.store.parent.mkdir(parents=True, exist_ok=True)
                partial = self.store.with_name(self.store.name + ".tmp")
                partial.write_text(json.dumps(self.known), encoding="utf-8")
                partial.replace(self.store)
        finally:
            self.reading = None

    async def run(self, closing: asyncio.Event) -> None:
        await closing.wait()
        if task := self.reading:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _quantities(text: str) -> dict[int, int]:
    """`332:2,41:10` as amounts by recipe ID."""
    found: dict[int, int] = {}
    for part in filter(None, text.split(",")):
        ident, _, amount = part.partition(":")
        if not (ident.isdecimal() and amount.isdecimal()) or len(part) > 20:
            raise web.HTTPBadRequest()
        found[int(ident)] = min(max(int(amount), 1), 1_000_000)
    return found


def register(
    app: web.Application,
    service: Gateway,
    check_host: Callable[[web.Request], None],
    industry: Callable[[], Awaitable[Row]],
    store: Path,
) -> Callable[[asyncio.Event], Awaitable[None]]:
    tracked = Tracked(service, industry, store)

    async def api(request: web.Request) -> web.Response:
        check_host(request)
        body = await tracked.read(
            _quantities(request.query.get("amounts", "")),
            fresh=request.query.get("fresh") == "1",
        )
        return web.json_response(body, headers={"Cache-Control": "no-store"})

    async def plan(request: web.Request) -> web.Response:
        check_host(request)
        amount = request.query.get("amount", "1")
        item = request.query.get("item", "")
        if not item.strip() or not amount.isdecimal() or not 1 <= int(amount) <= 10**6:
            raise web.HTTPBadRequest()
        body = await tracked.plan(item, int(amount))
        return web.json_response(body, headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/tracked", api)
    app.router.add_get("/api/craft/plan", plan)
    return tracked.run
