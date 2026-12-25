"""Records: mining and combat from the game's own logs, where to get a material
and which systems were visited. Read only; log text never leaves this machine.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import sys
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from aiohttp import web

from .gateway import Gateway
from .resource_log import read_records

Row = dict[str, object]
Check = Callable[[web.Request], None]

NEARBY_M = 200_000
MAX_DEPTH = 5
# A pause longer than this is not mining time.
MINING_GAP_S = 300
STAMP = "%Y.%m.%d %H:%M:%S"

LINE = re.compile(r"^\ufeff?\[ (\d{4}\.\d\d\.\d\d \d\d:\d\d:\d\d) \] (.*)$")
TAGS = re.compile(r"<[^>]*>")
MINED = re.compile(r"^\(mining\) You mined ([\d,.]+) units? of (.+?)\s*$")
HIT = re.compile(r"^\(combat\) ([\d,.]+) (to|from) (.+?) - (?:.* - )?[^-]+$")
MISS = re.compile(r"^\(combat\) (.+?) misses you completely")
MARKS = ("(mining)", "(combat)", "Keeper > Channel changed")
SYSTEM = re.compile(r"Keeper > Channel changed to Local : (.+?)\s*$")


@dataclass(frozen=True, slots=True)
class Event:
    ts: str
    kind: str  # mined, dealt, received, miss, system
    name: str
    amount: float = 0.0


def parse_lines(lines: Iterable[str]) -> list[Event]:
    """Events from gamelog or Local chatlog lines; everything else is ignored."""
    events: list[Event] = []
    for raw in lines:
        # Most lines are neither: skip them before the costlier patterns.
        if not any(mark in raw for mark in MARKS):
            continue
        line = LINE.match(raw.strip())
        if not line:
            continue
        ts, body = line.groups()
        if system := SYSTEM.match(body):
            events.append(Event(ts, "system", system[1]))
            continue
        if not body.startswith(("(mining)", "(combat)")):
            continue
        body = TAGS.sub("", body)
        if mined := MINED.match(body):
            events.append(Event(ts, "mined", mined[2], _amount(mined[1])))
        elif hit := HIT.match(body):
            kind = "dealt" if hit[2] == "to" else "received"
            events.append(Event(ts, kind, hit[3], _amount(hit[1])))
        elif miss := MISS.match(body):
            events.append(Event(ts, "miss", miss[1]))
    return events


def _amount(text: str) -> float:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return 0.0


def default_log_dir() -> Path | None:
    """The game writes under Documents, which OneDrive may have moved."""
    homes: list[Path] = []
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion"
                r"\Explorer\User Shell Folders",
            ) as key:
                value = str(winreg.QueryValueEx(key, "Personal")[0])
                homes.append(Path(winreg.ExpandEnvironmentStrings(value)))
        except OSError:
            pass
    homes += [Path.home() / "Documents", Path.home() / "OneDrive" / "Documents"]
    for home in homes:
        if (logs := home / "Frontier" / "logs").is_dir():
            return logs
    return None


class Logs:
    """Parsed log files, reread only when a file changes."""

    def __init__(self, directory: Callable[[], Path | None] = default_log_dir) -> None:
        self.directory = directory
        self.files: dict[Path, tuple[int, int, list[Event]]] = {}

    def events(self) -> tuple[bool, list[Event]]:
        root = self.directory()
        if root is None:
            return False, []
        events: list[Event] = []
        for folder, pattern, encoding in (
            ("Gamelogs", "*.txt", "utf-8"),
            ("Chatlogs", "Local_*.txt", "utf-16"),
        ):
            for path in (root / folder).glob(pattern):
                try:
                    stat = path.stat()
                    old = self.files.get(path)
                    if not old or old[:2] != (stat.st_mtime_ns, stat.st_size):
                        text = path.read_text(encoding=encoding, errors="replace")
                        old = (
                            stat.st_mtime_ns,
                            stat.st_size,
                            parse_lines(text.splitlines()),
                        )
                        self.files[path] = old
                    events += old[2]
                except (OSError, UnicodeError):
                    continue
        # Log times are all the same clock, so text order is time order.
        events.sort(key=lambda e: e.ts)
        return True, events


def _iso(ts: str) -> str:
    return ts.replace(".", "-").replace(" ", "T") + "Z"


def _seconds(ts: str) -> float:
    return datetime.strptime(ts, STAMP).replace(tzinfo=UTC).timestamp()


def summarize(events: list[Event], since: str = "") -> Row:
    """Mining yield, combat totals and system visits from time-ordered events."""
    system: str | None = None
    ores: dict[str, Row] = {}
    foes: dict[str, Row] = {}
    visits: list[Row] = []
    mining_s = 0.0
    last_mined: float | None = None
    for event in events:
        if event.kind == "system":
            if event.name != system and event.ts >= since:
                visits.append({"system": event.name, "ts": _iso(event.ts)})
            system = event.name
            continue
        if event.ts < since:
            continue
        if event.kind == "mined":
            now = _seconds(event.ts)
            if last_mined is not None and now - last_mined <= MINING_GAP_S:
                mining_s += now - last_mined
            last_mined = now
            ore = ores.setdefault(
                event.name,
                {"ore": event.name, "units": 0.0, "cycles": 0, "systems": {}},
            )
            ore["units"] = cast(float, ore["units"]) + event.amount
            ore["cycles"] = cast(int, ore["cycles"]) + 1
            ore["last"] = _iso(event.ts)
            if system:
                where = cast(dict[str, float], ore["systems"])
                where[system] = where.get(system, 0.0) + event.amount
            continue
        foe = foes.setdefault(
            event.name,
            {
                "name": event.name,
                "dealt": 0.0,
                "received": 0.0,
                "hits_dealt": 0,
                "hits_taken": 0,
                "misses_taken": 0,
            },
        )
        foe["last"] = _iso(event.ts)
        if event.kind == "miss":
            foe["misses_taken"] = cast(int, foe["misses_taken"]) + 1
            continue
        hits = "hits_dealt" if event.kind == "dealt" else "hits_taken"
        foe[event.kind] = cast(float, foe[event.kind]) + event.amount
        foe[hits] = cast(int, foe[hits]) + 1

    mined = sorted(ores.values(), key=lambda o: -cast(float, o["units"]))
    units = sum(cast(float, o["units"]) for o in mined)
    fought = sorted(
        foes.values(),
        key=lambda f: -(cast(float, f["dealt"]) + cast(float, f["received"])),
    )
    totals = {
        key: sum(cast(float, f[key]) for f in fought)
        for key in ("dealt", "received", "hits_dealt", "hits_taken", "misses_taken")
    }
    systems: dict[str, Row] = {}
    for visit in visits:
        name = cast(str, visit["system"])
        seen = systems.setdefault(name, {"system": name, "visits": 0})
        seen["visits"] = cast(int, seen["visits"]) + 1
        seen["last"] = visit["ts"]
    for ore in mined:
        for name in cast(dict[str, float], ore["systems"]):
            if name in systems:
                systems[name].setdefault("ores", [])
                cast(list[object], systems[name]["ores"]).append(ore["ore"])
    return {
        "mining": mined,
        "mining_units": units,
        "mining_minutes": round(mining_s / 60, 1),
        "units_per_hour": round(units / mining_s * 3600) if mining_s >= 60 else None,
        "combat": {**totals, "foes": fought},
        "visits": visits[::-1][:100],
        "systems": sorted(systems.values(), key=lambda s: str(s["last"]), reverse=True),
    }


# --- Where does it come from, how is it made -----------------------------------


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[Row]:
    if not isinstance(value, list):
        return []
    return [cast(Row, v) for v in cast(list[object], value) if isinstance(v, dict)]


def _num(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _key(name: object) -> str:
    return str(name or "").strip().lower()


def recipe_names(recipes: list[Row]) -> set[str]:
    return {
        str(part["name"])
        for recipe in recipes
        for side in ("inputs_per_run", "outputs_per_run")
        for part in _rows(recipe.get(side))
        # Trait inputs ("Any item carrying ...") are not items.
        if part.get("name") and part.get("type_id") is not None
    }


def match_name(query: str, names: Iterable[str]) -> tuple[str | None, list[str]]:
    """The exact or only match, else the candidates to choose from."""
    wanted = _key(query)
    found = sorted({n for n in names if wanted and wanted in n.lower()})
    for name in found:
        if name.lower() == wanted:
            return name, []
    return (found[0], []) if len(found) == 1 else (None, found[:30])


@dataclass
class Sources:
    """Places a raw material has been seen: near the ship, in logs, on record."""

    nearby: list[Row]
    mined: list[Row]  # summarize()["mining"]
    seen: list[Row]  # resource log records

    def of(self, name: str) -> Row:
        wanted = _key(name)
        near = sorted(
            (
                {"name": o.get("name") or o.get("type_name"), "distance": o["distance"]}
                for o in self.nearby
                if not o.get("emptied")
                and wanted in (_key(o.get("type_name")), _key(o.get("name")))
                and "distance" in o
            ),
            key=lambda o: _num(o["distance"]),
        )
        mined = [
            {"system": system, "units": units, "last": ore["last"]}
            for ore in self.mined
            if _key(ore["ore"]) == wanted
            for system, units in cast(dict[str, float], ore["systems"]).items()
        ]
        seen: dict[tuple[str, str], Row] = {}
        for record in self.seen:
            if _key(record.get("type_name")) == wanted:
                place = {k: record.get(k) for k in ("system", "location", "ts")}
                seen[(_key(place["system"]), _key(place["location"]))] = place
        return {
            "nearby": near[:3],
            "mined": sorted(mined, key=lambda m: -_num(m["units"]))[:3],
            "seen": sorted(seen.values(), key=lambda s: str(s["ts"]), reverse=True)[:3],
        }


def bill(
    name: str,
    quantity: float,
    recipes: list[Row],
    cargo: list[Row],
    sources: Sources,
) -> Row:
    """An input tree for making `quantity` more of an item, and what is missing."""
    stock: dict[object, float] = {}
    held: dict[str, float] = {}
    for item in cargo:
        tid = item.get("type_id")
        stock[tid] = stock.get(tid, 0.0) + _num(item.get("quantity"))
        label = _key(item.get("type_name") or item.get("name"))
        held[label] = held.get(label, 0.0) + _num(item.get("quantity"))
    by_output: dict[object, list[tuple[Row, Row]]] = {}
    for recipe in recipes:
        for out in _rows(recipe.get("outputs_per_run")):
            by_output.setdefault(out.get("type_id"), []).append((recipe, out))
    ids = {
        _key(part.get("name")): part.get("type_id")
        for recipe in recipes
        for side in ("inputs_per_run", "outputs_per_run")
        for part in _rows(recipe.get(side))
    }
    missing: dict[tuple[str, str], Row] = {}

    def rank(choice: tuple[Row, Row]) -> tuple[int, int, int, float]:
        recipe, out = choice
        inputs = _rows(recipe.get("inputs_per_run"))
        covered = all(
            stock.get(i.get("type_id"), 0.0) >= _num(i.get("per_run")) for i in inputs
        )
        found = [sources.of(str(i.get("name"))) for i in inputs]
        near = any(f["nearby"] for f in found)
        known = any(f["mined"] or f["seen"] for f in found)
        return (covered, near, known, _num(out.get("per_run")))

    def make(node: Row, tid: object, need: float, path: frozenset[object]) -> None:
        choices = [
            c
            for c in by_output.get(tid, [])
            # Never make something out of itself.
            if not any(
                i.get("type_id") in path | {tid}
                for i in _rows(c[0].get("inputs_per_run"))
            )
        ]
        if tid is None or not choices or len(path) >= MAX_DEPTH or need <= 0:
            return
        choices.sort(key=rank, reverse=True)
        recipe, out = choices[0]
        per_run = _num(out.get("per_run"))
        if per_run <= 0:
            return
        runs = math.ceil(need / per_run)
        node["via"] = {
            "recipe": recipe.get("name"),
            "kind": recipe.get("kind"),
            "facility": _row(recipe.get("facility")).get("name"),
            "runs": runs,
            "seconds": runs * _num(recipe.get("run_seconds")),
            "alternatives": sorted(
                {str(r.get("name")) for r, _ in choices[1:]} - {str(recipe.get("name"))}
            )[:6],
            "inputs": [
                take(part, runs, path | {tid})
                for part in _rows(recipe.get("inputs_per_run"))
            ],
        }

    def take(part: Row, runs: int, path: frozenset[object]) -> Row:
        tid, label = part.get("type_id"), str(part.get("name"))
        need = _num(part.get("per_run")) * runs
        accepted = [q.get("type_id") for q in _rows(part.get("qualifying_types"))]
        have = 0.0
        for candidate in [tid] if tid is not None else accepted:
            used = min(stock.get(candidate, 0.0), need - have)
            have += used
            if candidate in stock:
                stock[candidate] -= used
        node: Row = {
            "name": label,
            "unit": part.get("unit"),
            "need": need,
            "have": have,
            "missing": max(0.0, need - have),
        }
        if tid is None:
            node["any_of"] = [
                str(q.get("type_name")) for q in _rows(part.get("qualifying_types"))
            ]
        if node["missing"]:
            item = label
            if tid is None:
                # A trait input: follow the accepted material easiest to make.
                options = [
                    (rank(choice), str(q.get("type_name")), q.get("type_id"))
                    for q in _rows(part.get("qualifying_types"))
                    for choice in by_output.get(q.get("type_id"), [])
                ]
                if options:
                    _, item, chosen = max(options, key=lambda o: o[0])
                    make(node, chosen, _num(node["missing"]), path)
                    if "via" in node:
                        node["using"] = item
            else:
                make(node, tid, _num(node["missing"]), path)
            found = sources.of(item)
            if any(found.values()):
                node["sources"] = found
            if "via" not in node:
                key = (label, str(part.get("unit") or ""))
                total = missing.setdefault(
                    key, {"name": label, "unit": key[1], "quantity": 0.0}
                )
                total["quantity"] = _num(total["quantity"]) + _num(node["missing"])
        return node

    tid = ids.get(_key(name))
    tree: Row = {"name": name, "need": quantity, "have": held.get(_key(name), 0.0)}
    make(tree, tid, quantity, frozenset())
    tree["sources"] = sources.of(name)
    return {"tree": tree, "missing": list(missing.values())}


def cached_recipes(path: Path) -> dict[int, list[Row]]:
    """The recipe cache the industry views keep, at any age."""
    try:
        saved = _row(cast(object, json.loads(path.read_text(encoding="utf-8"))))
        return {int(k): _rows(_row(v).get("recipes")) for k, v in saved.items()}
    except (OSError, ValueError):
        return {}


async def game_facts(service: Gateway, cache: Path) -> Row:
    """Recipes, cargo and nearby objects; what the game will not say is left out."""
    state = await service.read_commands(
        [
            ("list_industry", {}),
            ("list_cargo", {}),
            ("list_nearby", {"distance": NEARBY_M}),
        ]
    )
    commands = _row(state.get("commands"))

    def result(name: str) -> Row:
        return _row(_row(commands.get(name)).get("result"))

    by_module = cached_recipes(cache)
    names = {
        m.get("module_id"): m.get("name")
        for m in _rows(result("list_industry").get("modules"))
    }
    unread = [m for m in names if isinstance(m, int) and m not in by_module]
    if unread:
        got = _row((await service.read_recipes_for_modules(unread)).get("modules"))
        for module in unread:
            reply = _row(got.get(str(module)))
            by_module[module] = _rows(_row(reply.get("result")).get("recipes"))
    recipes: dict[tuple[object, object], Row] = {}
    for module, rows in by_module.items():
        for recipe in rows:
            facility = {"module_id": module, "name": names.get(module)}
            key = (recipe.get("kind"), recipe.get("recipe_id"))
            if key not in recipes or module in names:
                recipes[key] = {"facility": facility, **recipe}
    return {
        "reason": None if state.get("available") else state.get("reason"),
        "recipes": list(recipes.values()),
        "cargo": _rows(result("list_cargo").get("items")),
        "nearby": _rows(result("list_nearby").get("objects")),
    }


def register(
    app: web.Application,
    service: Gateway,
    check_host: Check,
    home: Path | None = None,
    logs: Logs | None = None,
) -> Callable[[asyncio.Event], Awaitable[None]] | None:
    data = home or Path.home() / ".quartermaster"
    source = logs or Logs()

    def since(request: web.Request) -> str:
        try:
            days = int(request.query.get("days", "0"))
        except ValueError:
            raise web.HTTPBadRequest() from None
        if not 0 <= days <= 3650:
            raise web.HTTPBadRequest()
        return (
            (datetime.now(UTC) - timedelta(days=days)).strftime(STAMP) if days else ""
        )

    def overview(start: str) -> Row:
        found, events = source.events()
        places = read_records(data, limit=500)
        return {
            "logs": found,
            **summarize(events, start),
            "places": places[::-1][:100],
        }

    async def records(request: web.Request) -> web.Response:
        check_host(request)
        body = await asyncio.to_thread(overview, since(request))
        return web.json_response(body, headers={"Cache-Control": "no-store"})

    async def find(request: web.Request) -> web.Response:
        check_host(request)
        query = request.query.get("item", "").strip()[:80]
        try:
            quantity = float(request.query.get("quantity", "1"))
        except ValueError:
            raise web.HTTPBadRequest() from None
        if not query or not 0 < quantity <= 1e9:
            raise web.HTTPBadRequest()
        facts = await game_facts(service, data / "recipes-cache.json")
        history = await asyncio.to_thread(overview, "")
        sources = Sources(
            _rows(facts["nearby"]),
            _rows(history["mining"]),
            read_records(data, limit=2000),
        )
        recipes, cargo = _rows(facts["recipes"]), _rows(facts["cargo"])
        known = recipe_names(recipes)
        known |= {str(ore["ore"]) for ore in sources.mined}
        for row in [*cargo, *sources.nearby, *sources.seen]:
            if label := row.get("type_name"):
                known.add(str(label))
        item, candidates = match_name(query, known)
        body: Row = {"reason": facts["reason"], "item": item, "matches": candidates}
        if item:
            body.update(bill(item, quantity, recipes, cargo, sources))
        return web.json_response(body, headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/records", records)
    app.router.add_get("/api/records/find", find)
    return None
