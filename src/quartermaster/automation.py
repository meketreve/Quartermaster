"""Opt-in automations run by the host: refine, stock, queue, mine, collect, alarm.

They live here rather than in a browser tab so a held mining beam is always
watched and released. Every switch starts off when the host starts; only the
settings are saved. Finished facility jobs are the exception: whoever started
them, they are always collected. One industry or mining write is sent per step, and the next
step reads the game again before deciding.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from .industry_plan import countable
from .protocol import Row

SWITCHES = (
    "refine",
    "stock",
    "queue",
    "mine",
    "collect",
    "alarm",
    "stop_on_alarm",
    "cycle",
    "care",
    "refuel",
    "repair",
)
KEPT = ("care", "refuel", "repair")  # the switches that survive a restart
TICK_S = 2.0
INDUSTRY_EVERY_S = 6.0
# Facilities change when a job ends, which the game announces, or by hand.
FACILITIES_S = 60.0
GRACE_S = 0.5  # what a step waits for the industry work before moving on
LOOT_RANGE_M = 2500
# The game needs seconds to list recipes and answers nothing else meanwhile.
# In between, `recount` follows the cargo.
RECIPES_S = 1800.0  # they also count storage in range, which the cargo does not show
REFUSED_S = 180.0  # between readings made because the game refused a job
COLLECT_RETRY_S = 60.0  # after the game refused, as with no room in cargo
RECIPES_RETRY_S = 60.0  # after a reading failed: asking again makes it worse
# The game category of rocks and of the pieces mining leaves floating.
ROCKS = 25
# Wreckage a mining laser cuts; the pieces it ejects are then taken.
CUTTABLE = "cuttable container debris"
# Floating salvage, such as Debris: taken like a mined piece.
SALVAGE = 17
MAX_RUNS = 50
# The game stalls around every start and collection, so queued jobs run longer.
QUEUE_JOB_S = 600.0
# For the same reason, work is shared between facilities only when each gets this.
SHARE_S = 60.0
# Automations that add to or rely on room in cargo.
LIMITED = ("refine", "stock", "queue", "mine", "collect")
CARGO_LIMIT = 90
# Automations paused while the hull is below the threshold; the alarm never is.
HULL_PAUSED = ("mine", "collect", "refine", "stock", "queue")
HULL_MIN = 50
MAX_LASERS = 2
MAX_JOBS = 20
# Ticks a beam may hit nothing before the aim moves or the rock is given up.
MISS_LIMIT = 3
# Crosshair offsets from a rock's centre in metres, tried in turn.
FACES = (
    (15.0, 0.0, 0.0),
    (-15.0, 0.0, 0.0),
    (0.0, 15.0, 0.0),
    (0.0, -15.0, 0.0),
    (0.0, 0.0, 15.0),
    (0.0, 0.0, -15.0),
)
# Rocks whose analysis is read when a material is preferred.
ANALYZED = 8
# Game categories the alarm looks at: piloted hulls and NPC entities.
SHIPS = 6
ENTITIES = 11
# The mine, shield, refine cycle.
SAFE_S = 30.0  # quiet time before the shield comes down
# An NPC counts only this near, once it has closed this much or is very near.
NPC_RANGE_M = 10000
APPROACH_M = 1000
NPC_NEAR_M = 3000
# Unreadable surroundings for this many steps are treated as a threat.
BLIND_STEPS = 3
TAKE_TRIES = 5
# Consumables kept in stock, and the Shell effect each one stops.
REMEDIES = {
    "heat": "Thermal Salve",
    "feralization": "Psyche Inoculation",
    "temporal_drift": "Phase Reagent",
}
HEALING = "Homeostatic Inoculation"  # treats the injuries themselves
CONSUMABLES = (*REMEDIES.values(), HEALING)
CARE_KEEP = 5
# The tank empties over hours, and every question slows the game.
REFUEL_EVERY_S = 60.0
REFUEL_RETRY_S = 600.0  # after a fuel was refused or did not go in
REFUEL_MIN = 50
# Section Repair Units: started below this hull, stopped once it is whole.
REPAIR_MIN = 70
HULL_WHOLE = 99.9
REPAIR_EVERY_S = 10.0  # only the vitals, which other automations read anyway
REPAIR_WATCH_S = 30.0  # while repairing, the modules are read too
REPAIR_STALL_S = 300.0  # running this long without gain: something else is wrong
REPAIR_RETRY_S = 600.0
# Errors that repeating will not fix.
FATAL = ("access denied", "permission denied", "grant", "waiting for saved")


def _rows(value: object) -> list[Row]:
    if not isinstance(value, list):
        return []
    return [cast(Row, v) for v in cast(list[object], value) if isinstance(v, dict)]


def _row(value: object) -> Row:
    return cast(Row, value) if isinstance(value, dict) else {}


def _num(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _fill(cargo: Row) -> float | None:
    """How full the holds are, in percent. An overfilled bin adds no room."""
    holds = _rows(cargo.get("containers"))
    capacity = sum(_num(h.get("capacity")) for h in holds)
    if capacity <= 0:
        return None
    room = sum(max(0.0, _num(h.get("free"))) for h in holds)
    return round(100 * (1 - room / capacity), 1)


def _name(value: object) -> str:
    return value.strip().lower() if isinstance(value, str) else ""


def _named(name: str) -> Callable[[Row], bool]:
    return lambda row: _name(row.get("type_name")) == name


def _of_type(type_id: object) -> Callable[[Row], bool]:
    return lambda row: row.get("type_id") == type_id


def _coming(modules: list[Row], matches: Callable[[Row], bool]) -> float:
    """How many of an item the current jobs will make."""
    return sum(
        _num(o.get("quantity"))
        for m in modules
        for o in _rows(_row(m.get("job")).get("makes"))
        if matches(o)
    )


def _shield(modules: Row) -> Row | None:
    """The Displacement Shield, when one is online."""
    return next(
        (
            m
            for m in _rows(modules.get("modules"))
            if m.get("online")
            and _name(m.get("group_name")) == "countermeasure"
            and "shield" in _name(m.get("type_name"))
        ),
        None,
    )


def _undisturbed(industry: Row) -> float:
    """Seconds until a running job ends, as far as the facilities can say."""
    left = FACILITIES_S
    for module in _rows(industry.get("modules")):
        if job := _row(module.get("job")):
            running = job.get("state") == "running" and "seconds_left" in job
            left = min(left, _num(job["seconds_left"]) + 0.5 if running else 0.0)
    return left


def recount(
    recipe: Row, before: dict[object, float] | None, cargo: dict[object, float]
) -> Row:
    """The recipe as the game would list it with this cargo.

    An input that several types can fill counts the type there is most of, as
    the game does. What it counted beyond the cargo is taken as unchanged.
    """
    inputs = _rows(recipe.get("inputs_per_run"))
    if before is None or before == cargo or not inputs:
        return recipe
    counted: list[Row] = []
    covered = _num(recipe.get("max_runs")) or math.inf
    for entry in inputs:
        types = [entry.get("type_id")] if entry.get("type_id") else []
        types += [q.get("type_id") for q in _rows(entry.get("qualifying_types"))]
        listed = _num(entry.get("you_have"))
        # The game counts the type there is most of, except where it prefers
        # another. The amount tells which one: keep to it while enough is left.
        most = max((before.get(t, 0.0) for t in types), default=0.0)
        picked = [
            t
            for t in types
            if 0 < listed < most - 0.5
            and abs(before.get(t, 0.0) - listed) < 0.5
            and cargo.get(t, 0.0) >= _num(entry.get("per_run"))
        ]
        types = picked[:1] or types
        was = max((before.get(t, 0.0) for t in types), default=0.0)
        now = max((cargo.get(t, 0.0) for t in types), default=0.0)
        have = now + max(0.0, listed - was)
        counted.append({**entry, "you_have": have})
        if per_run := _num(entry.get("per_run")):
            covered = min(covered, math.floor(have / per_run + 1e-9))
    if covered == math.inf:
        return recipe
    return {**recipe, "inputs_per_run": counted, "runs_covered": covered}


def _call_key(name: str, arguments: Row) -> str:
    return name + json.dumps(arguments, sort_keys=True)


OVERVIEW: tuple[str, Row] = ("list_overview", {"limit": 500})
LOOTABLE: tuple[str, Row] = ("list_overview", {"limit": 500, "lootable_only": True})
PIECES: tuple[str, Row] = (
    "list_nearby",
    {"category_ids": [ROCKS, SALVAGE], "distance": LOOT_RANGE_M},
)


@dataclass(frozen=True)
class Contact:
    ball: int
    name: str
    group: str
    distance: float
    lootable: bool


@dataclass
class Beam:
    """A laser this host is holding."""

    target: int | None
    misses: int = 0
    face: int = 0


@dataclass
class Listing:
    """One facility's recipes, and the cargo they were read with."""

    cargo: dict[object, float]  # by type ID
    read_at: float
    recipes: list[Row]
    wrong: bool = False  # the game refused what it promised


@dataclass(frozen=True)
class Ports:
    """The host operations the automations use."""

    read: Callable[[list[tuple[str, Row]]], Awaitable[dict[str, object]]]
    act: Callable[[str, Row, str], Awaitable[dict[str, object]]]
    # Reads that may take seconds, on a connection of their own.
    slow: Callable[[list[tuple[str, Row]]], Awaitable[dict[str, object]]] | None = None


class Automation:
    def __init__(
        self,
        ports: Ports,
        store: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        care: bool = False,
    ) -> None:
        self.ports = ports
        self.store = store
        self.clock = clock
        self.enabled: dict[str, bool] = dict.fromkeys(SWITCHES, False)
        self.enabled["stop_on_alarm"] = True
        self.enabled["care"] = care
        self.care_keep = CARE_KEEP
        self.refuel_min = REFUEL_MIN
        self.refuel_filter = ""
        self.fuel: float | None = None  # percent of the tank
        self._loaded: tuple[object, float] | None = None  # fuel sent, level before
        self.repair_min = REPAIR_MIN
        self._mending: bool | None = None  # None until the units were looked at
        self._mended: tuple[float, float] | None = None  # last hull, when it rose
        self._short = False  # some consumable is below care_keep
        self.refine_filter = ""
        self.mine_filter = ""
        self.mine_material = ""
        self.hull_min = HULL_MIN
        self.hull: float | None = None
        self.held = ""  # why the hull threshold holds the automations back
        self.jobs: list[Row] = []  # the production queue
        self._job_seq = 0
        self.alarm_radius_m = 20000
        self.alarm_lines = True  # red lines to threats, in the game
        self.overlay_opacity = 92
        self.rules: list[Row] = []
        self.messages: dict[str, str] = {}
        self.stock_status: dict[str, str] = {}
        self.alarm: Row = {"state": "off", "threats": []}
        self.cycle_minutes = 0  # 0 runs until the cargo is full
        self.phase = "off"  # off, mining or shielded
        self._threats: list[Row] = []
        self._started = 0.0
        self._clear_since: float | None = None
        self._blind = 0
        self._npcs: dict[str, float] = {}  # distance when first seen
        self._closing: set[str] = set()
        self._left: int | None = None  # pieces still to collect
        self._tries: dict[tuple[str, int], int] = {}
        self._refining: bool | None = None  # None until read
        self._refused = 0
        self.cargo_limit: dict[str, int] = dict.fromkeys(LIMITED, CARGO_LIMIT)
        self.cargo_fill: float | None = None
        self.beams: dict[int, Beam] = {}  # by laser module held by this host
        self._failure_seq: int | None = None
        self._mine_wait: dict[int, float] = {}  # by laser module
        self._lens: dict[int, object] = {}  # charge type last seen loaded
        self._loads: dict[int, int] = {}  # reloads sent and not yet seen
        self._shares: dict[tuple[int, str], tuple[float, float]] = {}  # read at, share
        self._industry_at = -math.inf
        self._listings: dict[int, Listing] = {}  # recipes by facility
        self._making: asyncio.Task[None] | None = None  # industry work under way
        self._facilities: Row | None = None  # the last list_industry still current
        self._facilities_until = -math.inf
        self._epoch = 0  # counts what makes an earlier look at the ore outdated
        self._replies: dict[str, Row | None] = {}  # what this step has read
        self._cooldown: dict[object, float] = {}
        self._lock = asyncio.Lock()
        self._load()

    # Settings

    def _load(self) -> None:
        if not self.store:
            return
        try:
            saved = _row(json.loads(self.store.read_text(encoding="utf-8")))
            self._apply(
                {
                    k: v
                    for k, v in saved.items()
                    if k in KEPT or k not in (*SWITCHES, "jobs")
                }
            )
        except (OSError, ValueError):
            return
        for job in _rows(saved.get("jobs"))[:MAX_JOBS]:
            item, quantity = job.get("item"), job.get("quantity")
            if (
                isinstance(item, str)
                and type(quantity) is int
                and type(job.get("id")) is int
            ):
                self.jobs.append(dict(job))
                self._job_seq = max(self._job_seq, cast(int, job["id"]))

    def _save(self) -> None:
        if not self.store:
            return
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            self.store.write_text(json.dumps(self.settings()), encoding="utf-8")
        except OSError:
            self.messages["settings"] = "Could not save automation settings."

    def settings(self) -> Row:
        return {
            "refine_filter": self.refine_filter,
            "mine_filter": self.mine_filter,
            "mine_material": self.mine_material,
            "hull_min": self.hull_min,
            "jobs": [dict(job) for job in self.jobs],
            "alarm_radius_m": self.alarm_radius_m,
            "alarm_lines": self.alarm_lines,
            "cycle_minutes": self.cycle_minutes,
            **{name: self.enabled[name] for name in KEPT},
            "refuel_min": self.refuel_min,
            "refuel_filter": self.refuel_filter,
            "repair_min": self.repair_min,
            "care_keep": self.care_keep,
            "rules": self.rules,
            "cargo_limit": dict(self.cargo_limit),
            "overlay_opacity": self.overlay_opacity,
        }

    def _apply(self, body: Row) -> None:
        """Validate every field before changing any of them."""
        changes: dict[str, object] = {}
        for key, value in body.items():
            if key in SWITCHES and type(value) is bool:
                changes[key] = value
            elif key in (
                "refine_filter",
                "mine_filter",
                "mine_material",
                "refuel_filter",
            ) and isinstance(value, str):
                changes[key] = value.strip()[:60]
            elif (
                type(value) is int
                and (
                    (key == "hull_min" and 0 <= value <= 99)
                    or (key == "cycle_minutes" and 0 <= value <= 1440)
                    or (key == "care_keep" and 1 <= value <= 100)
                    or (key in ("refuel_min", "repair_min") and 1 <= value <= 95)
                )
                or key == "alarm_lines"
                and type(value) is bool
            ):
                changes[key] = value
            elif key in ("queue_add", "queue_remove", "queue_pause"):
                changes["jobs"] = self._edit_queue(key, value)
            elif (
                (
                    key == "alarm_radius_m"
                    and type(value) is int
                    and 100 <= value <= 10_000_000
                )
                or key == "overlay_opacity"
                and type(value) is int
                and 40 <= value <= 100
            ):
                changes[key] = value
            elif key == "cargo_limit" and isinstance(value, dict):
                limits = _row(cast(object, value))
                if not all(
                    name in LIMITED and type(v) is int and 10 <= v <= 100
                    for name, v in limits.items()
                ):
                    raise ValueError("cargo limits are percentages from 10 to 100")
                changes[key] = {**self.cargo_limit, **cast(dict[str, int], limits)}
            elif key == "rules" and isinstance(value, list):
                parsed: list[Row] = []
                for raw in cast(list[object], value):
                    rule = _row(raw)
                    item, keep = rule.get("item"), rule.get("keep")
                    if (
                        not isinstance(item, str)
                        or not item.strip()
                        or type(keep) is not int
                        or not 1 <= keep <= 1_000_000
                    ):
                        raise ValueError("stock rules need an item and a keep amount")
                    parsed.append({"item": item.strip()[:60], "keep": keep})
                if len(parsed) > 20:
                    raise ValueError("at most 20 stock rules")
                changes[key] = parsed
            else:
                raise ValueError(f"invalid setting: {key}")
        for key, value in changes.items():
            if key in SWITCHES:
                self.enabled[key] = cast(bool, value)
            else:
                setattr(self, key, value)

    def _edit_queue(self, key: str, value: object) -> list[Row]:
        """The queue after one edit; nothing changes until every field passes."""
        if key == "queue_add" and isinstance(value, list):
            before, last = self.jobs, self._job_seq
            try:
                for one in _rows(cast(object, value)):
                    self.jobs = self._edit_queue(key, one)
                return self.jobs
            except ValueError:
                self._job_seq = last
                raise
            finally:
                self.jobs = before
        if key == "queue_add":
            row = _row(value)
            item, quantity = row.get("item"), row.get("quantity")
            if (
                not isinstance(item, str)
                or not item.strip()
                or type(quantity) is not int
                or not 1 <= quantity <= 1_000_000
            ):
                raise ValueError("a queue entry needs an item and a quantity")
            jobs = [j for j in self.jobs if not j.get("done")]
            if len(jobs) >= MAX_JOBS:
                raise ValueError(f"at most {MAX_JOBS} queue entries")
            self._job_seq += 1
            new: Row = {
                "id": self._job_seq,
                "item": item.strip()[:60],
                "quantity": quantity,
                "ordered": 0,
                "paused": False,
                "done": False,
                "status": "",
            }
            return [*jobs, new]
        if key == "queue_remove":
            return [j for j in self.jobs if j["id"] != value]
        row = _row(value)
        paused = row.get("paused")
        if type(paused) is not bool:
            raise ValueError("pausing needs a queue entry and true or false")
        return [
            {**j, "paused": paused} if j["id"] == row.get("id") else j
            for j in self.jobs
        ]

    async def configure(self, body: Row) -> Row:
        async with self._lock:
            self._apply(body)
            for key in SWITCHES:
                if body.get(key) is True:
                    self.messages.pop(key, None)
            for feature in ("refuel", "repair"):  # look again now
                if any(k.startswith(feature) for k in body):
                    self._cooldown = {
                        k: v
                        for k, v in self._cooldown.items()
                        if not (isinstance(k, tuple) and k[0] == feature)
                    }
                    self._loaded = None
                    self._mending = self._mended = None
            if "rules" in body:
                self.stock_status.clear()
            self._industry_at = -math.inf
            self._replies.clear()
            if any(k in KEPT or k not in SWITCHES for k in body):
                self._save()
            if body.get("cycle") is True:
                self.phase = "off"  # start over
            elif body.get("cycle") is False and self.phase != "off":
                self.messages["cycle"] = (
                    "stopped; the shield was left on"
                    if self.phase == "shielded"
                    else "stopped"
                )
                self.phase = "off"
            off = body.get("mine") is False or body.get("cycle") is False
            if off and not self._on("mine"):
                await self._release("stopped")
            if "hull_min" in body:
                self.held = ""
        return self.status()

    def status(self) -> Row:
        return {
            "enabled": dict(self.enabled),
            "phase": self.phase,
            **self.settings(),
            "messages": dict(self.messages),
            "stock_status": dict(self.stock_status),
            "cargo_fill": self.cargo_fill,
            "hull": self.hull,
            "fuel": self.fuel,
            "held": self.held,
            "alarm": self.alarm,
            "mining": bool(self.beams),
        }

    # Loop

    async def run(self, closing: asyncio.Event) -> None:
        try:
            while not closing.is_set():
                await self.step()
                try:
                    async with asyncio.timeout(TICK_S):
                        await closing.wait()
                except TimeoutError:
                    pass
        finally:
            if self._making:
                self._making.cancel()
                await asyncio.gather(self._making, return_exceptions=True)
            async with self._lock:
                await self._release("host stopping")

    async def step(self) -> None:
        async with self._lock:
            self._replies.clear()
            try:
                await self._read(self._needed())
            except Exception:  # noqa: BLE001 - each automation then asks for itself
                self._replies.clear()
            for name, work in (
                ("alarm", self._watch),
                ("care", self._care),
                ("hull", self._check_hull),
                ("refuel", self._refuel),
                ("repair", self._repair),
                ("cycle", self._cycle),
                ("mine", self._mine),
                ("collect", self._collect),
            ):
                await self._guard(name, work)
            # The game may take half a minute to answer here: never wait for it.
            if self._making is None or self._making.done():
                self._making = asyncio.create_task(
                    self._guard("industry", self._industry)
                )
            await asyncio.wait({self._making}, timeout=GRACE_S)

    async def _guard(self, name: str, work: Callable[[], Awaitable[None]]) -> None:
        try:
            await work()
        except Exception as exc:  # noqa: BLE001 - one must not stop the others
            self.messages[name] = f"error: {type(exc).__name__}"

    def makes(self) -> bool:
        """Whether any switch that runs facility jobs is on."""
        return any(
            self.enabled[n] for n in ("queue", "stock", "refine", "care", "cycle")
        )

    def job_ready(self) -> None:
        """The game announced a finished job: look at the facilities at once."""
        self._facilities = None
        self._industry_at = -math.inf

    def _waiting(self, key: object) -> bool:
        return self._cooldown.get(key, 0.0) > self.clock()

    def _wait(self, key: object, seconds: float) -> None:
        self._cooldown[key] = self.clock() + seconds

    async def _send(
        self, feature: str, command: str, arguments: Row, scope: str
    ) -> tuple[bool, str]:
        reply = await self._act(command, arguments, scope)
        inner = _row(reply.get("result"))
        ok = bool(reply.get("ok")) and inner.get("ok") is not False
        error = "" if ok else str(inner.get("error") or reply.get("error") or "failed")
        # The game's own words may contain any of these.
        fatal = not error.startswith("game refused") and any(
            word in error.lower() for word in FATAL
        )
        if feature in SWITCHES and fatal:
            if feature in ("mine", "collect", "refine"):
                self._off(feature, f"turned off: {error}")
            else:
                self.enabled[feature] = False
            self.messages[feature] = f"turned off: {error}"
        return ok, error

    async def _act(self, command: str, arguments: Row, scope: str) -> dict[str, object]:
        try:
            return await self.ports.act(command, arguments, scope)
        finally:
            # An action can change anything read before it.
            if command in (
                "start_job",
                "collect_output",
            ):  # sent beside the step, which reads for itself
                self._facilities = None
            else:
                self._replies.clear()

    async def _query(self, name: str, arguments: Row) -> Row | None:
        """One reading, shared within a step until something is sent."""
        key = _call_key(name, arguments)
        if key not in self._replies:
            await self._read([(name, arguments)])
        return self._replies[key]

    async def _read(self, calls: list[tuple[str, Row]]) -> None:
        """Read together what is not read yet. None marks what is unreadable."""
        left = {_call_key(*c): c for c in calls}
        left = {k: c for k, c in left.items() if k not in self._replies}
        while left:
            # Replies come back by command, so a repeated one waits its turn.
            group: dict[str, tuple[str, tuple[str, Row]]] = {}
            for key, call in left.items():
                group.setdefault(call[0], (key, call))
            state = await self.ports.read([c for _, c in group.values()])
            commands = _row(state.get("commands"))
            for name, (key, _) in group.items():
                reply = _row(commands.get(name))
                good = state.get("available") and reply.get("ok")
                self._replies[key] = _row(reply.get("result")) if good else None
                del left[key]

    def _needed(self) -> list[tuple[str, Row]]:
        """What this step will surely ask for. The rest is read when reached."""
        calls: list[tuple[str, Row]] = []
        if self._watching():
            calls += [("list_targets", {}), self._near()]
        if self.enabled["care"]:
            calls += [("get_shell_status", {}), ("list_cargo", {})]
        if self.hull_min and self._hull_matters():
            calls.append(("get_vitals", {}))
        if self.enabled["cycle"] or self._on("mine"):
            calls.append(("list_modules", {}))
        if self._on("mine") and not self.held and self._room("mine"):
            calls += [("list_cargo", {}), OVERVIEW]
        if self._on("collect") and not self._held_now():
            calls.append(("list_cargo", {}))
            if self._room("collect"):
                calls += [self._loot(), PIECES]
        return calls

    def _room(self, feature: str) -> bool:
        """Whether the last cargo reading left `feature` room to work."""
        limit = self.cargo_limit[feature]
        return limit >= 100 or self.cargo_fill is None or self.cargo_fill < limit

    async def _overview(self, call: tuple[str, Row]) -> list[Contact] | None:
        """What the HUD labels now, or None when unread: unknown is not empty.

        Read on demand: the host's sampled overview is too often stale to act on.
        """
        reply = await self._query(*call)
        if reply is None:
            return None
        return [
            Contact(
                int(str(o.get("ball_id"))),
                str(o.get("type_name") or "object"),
                str(o.get("group_name") or ""),
                _num(o.get("distance")),
                bool(o.get("lootable")),
            )
            for o in _rows(reply.get("objects"))
            if str(o.get("ball_id")).isdigit()
        ]

    def _no_room(self, feature: str, cargo: Row | None) -> str:
        """Why the cargo limit holds `feature` back, or "" when it may act."""
        fill = _fill(cargo) if cargo else None
        if fill is not None:
            self.cargo_fill = fill
        limit = self.cargo_limit[feature]
        if limit >= 100:  # 100 means no limit
            return ""
        if fill is None:
            return "paused: cargo unreadable"
        if fill >= limit:
            return f"paused: cargo {fill:g}% full (limit {limit}%)"
        return ""

    # Hull threshold

    def _hull_matters(self) -> bool:
        return any(self.enabled[n] for n in (*HULL_PAUSED, "cycle"))

    async def _check_hull(self) -> None:
        if not (self.hull_min and self._hull_matters()):
            self.held = ""
            return
        try:
            hull = await self._read_hull()
        finally:  # hold until read: unknown is not healthy
            self.held = "paused: hull unreadable"
        if hull is None:
            return
        self.held = (
            f"paused: hull at {self.hull:g}% (minimum {self.hull_min}%)"
            if hull < self.hull_min
            else ""
        )

    async def _read_hull(self) -> float | None:
        """The hull left in percent, or None when unread."""
        vitals = _row(await self._query("get_vitals", {}))
        total = _num(vitals.get("hull_hp"))
        self.hull = None
        if total > 0:
            left = max(0.0, total - _num(vitals.get("hull_damage")))
            self.hull = round(100 * left / total, 1)
        return self.hull

    # Cycle: mine and collect; shield up and refine while something is near

    def _on(self, name: str) -> bool:
        """Whether a feature runs now: the cycle drives some of them by phase."""
        if name == "care":  # only the printing waits for a shortage
            return self.enabled[name] and self._short
        if not self.enabled["cycle"]:
            return self.enabled[name]
        if name == "mine":
            return self.phase == "mining"
        if name == "collect":
            return self.phase != "off"
        if name == "refine":
            return self.phase == "shielded" or self.enabled[name]
        return self.phase != "shielded" and self.enabled[name]

    def _off(self, name: str, why: str) -> None:
        if self.enabled["cycle"]:
            self._end_cycle(why.removeprefix("turned off: "))
        else:
            self.enabled[name] = False

    def _end_cycle(self, why: str) -> None:
        self.enabled["cycle"] = False
        self.phase = "off"
        self.messages["cycle"] = f"turned off: {why}"

    def _held_now(self) -> str:
        # Behind the shield, collecting and refining are safe on a damaged hull.
        return "" if self.phase == "shielded" else self.held

    def _dangers(self) -> list[str]:
        """Pilots and anyone targeting you; NPCs only once they come for you."""
        found: list[str] = []
        seen: set[str] = set()
        for threat in self._threats:
            if threat.get("npc"):
                ball, distance = str(threat.get("ball")), _num(threat["distance_m"])
                seen.add(ball)
                first = self._npcs.setdefault(ball, distance)
                if first - distance >= APPROACH_M or distance <= NPC_NEAR_M:
                    self._closing.add(ball)
                if ball not in self._closing or distance > NPC_RANGE_M:
                    continue
            found.append(str(threat["name"]))
        if self.alarm.get("state") != "unknown":
            self._npcs = {k: v for k, v in self._npcs.items() if k in seen}
            self._closing &= seen
        return found

    async def _cycle(self) -> None:
        if not self.enabled["cycle"]:
            self.phase = "off"
            return
        modules = await self._query("list_modules", {})
        if modules is None:
            self.messages["cycle"] = "modules unavailable"
            return
        shield = _shield(modules)
        if shield is None:
            self._end_cycle("no online shield fitted")
            return
        if self.phase == "off":
            self.phase = "mining"
            self._started = self.clock()
            self._blind = 0
        dangers = self._dangers()
        self._blind = self._blind + 1 if self.alarm.get("state") == "unknown" else 0
        expired = bool(
            self.cycle_minutes
            and self.clock() - self._started >= self.cycle_minutes * 60
        )
        if self.phase == "mining":
            if not dangers and self._blind < BLIND_STEPS:
                if expired:
                    self._end_cycle(f"finished: {self.cycle_minutes} minutes")
                else:
                    self.messages["cycle"] = "mining and collecting"
                return
            self.phase = "shielded"
            self._clear_since = self._left = self._refining = None
            self._refused = 0
            self._epoch += 1
            self._industry_at = -math.inf

        if self.beams:
            await self._release("paused: shield up")
        refused = ""
        if not shield.get("active") and not self._waiting("shield"):
            self._wait("shield", 3)
            ok, error = await self._send(
                "cycle",
                "activate_module",
                {"module_id": shield["module_id"]},
                "ship",
            )
            if not self.enabled["cycle"]:
                self.phase = "off"
                return
            refused = "" if ok else f"could not raise the shield: {error}; "
        if dangers or self._blind:
            self._clear_since = None
            threat = ", ".join(dangers[:3]) or "surroundings unreadable"
            self.messages["cycle"] = f"{refused}shield up: {threat}"
            return
        if self._clear_since is None:
            self._clear_since = self.clock()
        waiting: list[str] = []
        if self.clock() - self._clear_since < SAFE_S:
            waiting.append("a quiet area")
        if self._left != 0:
            waiting.append("collecting")
        if self._refining is not False:
            waiting.append("refining")
        if waiting:
            self.messages["cycle"] = (
                f"{refused}shield up, waiting: {', '.join(waiting)}"
            )
            return
        if shield.get("active"):
            if not self._waiting("shield"):
                self._wait("shield", 3)
                await self._send(
                    "cycle",
                    "deactivate_module",
                    {"module_id": shield["module_id"]},
                    "ship",
                )
            self.messages["cycle"] = "lowering the shield"
            return
        if expired:
            self._end_cycle(f"finished: {self.cycle_minutes} minutes")
            return
        self.phase = "mining"
        self.messages["cycle"] = "mining and collecting"

    # Consumables: use each when the Shell needs it

    async def _care(self) -> None:
        if not self.enabled["care"]:
            self._short = False
            return
        shell = await self._query("get_shell_status", {})
        cargo = None if shell is None else await self._query("list_cargo", {})
        if shell is None or cargo is None:
            self._short = False
            self.messages["care"] = "shell or cargo unreadable"
            return
        have: dict[str, float] = {}
        items: dict[str, object] = {}
        for row in _rows(cargo.get("items")):
            key = _name(row.get("type_name"))
            have[key] = have.get(key, 0.0) + _num(row.get("quantity"))
            items.setdefault(key, row.get("item_id"))
        self._short = any(have.get(_name(n), 0) < self.care_keep for n in CONSUMABLES)
        wanted = [
            REMEDIES[str(e.get("key"))]
            for e in _rows(shell.get("effects"))
            if str(e.get("key")) in REMEDIES
            and (e.get("armed") or e.get("triggered"))
            and not e.get("immune")
        ]
        if _num(shell.get("shell_points")) > 0:
            wanted.append(HEALING)
        missing: list[str] = []
        for name in wanted:
            item = items.get(_name(name))
            if item is None:
                missing.append(name)
                continue
            if self._waiting(("use", name)):
                continue
            self._wait(("use", name), 30)
            ok, error = await self._send("care", "use_item", {"item_id": item}, "ship")
            if not ok and "not_used" in error:
                self._wait(("use", name), 300)
            self.messages["care"] = (
                f"used {name}" if ok else f"could not use {name}: {error}"
            )
            return
        if missing:
            self.messages["care"] = f"needed but not in cargo: {', '.join(missing)}"
        elif not wanted:
            self.messages["care"] = "shell fine"

    async def _refuel(self) -> None:
        """Fill the tank from the cargo once it is below the chosen level."""
        if not self.enabled["refuel"] or self._waiting(("refuel", "look")):
            return
        self._wait(("refuel", "look"), REFUEL_EVERY_S)
        vitals = _row(await self._query("get_vitals", {}))
        capacity = _num(vitals.get("fuel_capacity"))
        if capacity <= 0 or vitals.get("fuel") is None:
            self.fuel = None
            self.messages["refuel"] = "fuel unreadable"
            return
        level = 100 * _num(vitals["fuel"]) / capacity
        self.fuel = round(level, 1)
        if self._loaded:
            kind, before = self._loaded
            self._loaded = None
            if level <= before:  # accepted, but nothing went in
                self._wait(("refuel", kind), REFUEL_RETRY_S)
        if level >= self.refuel_min:
            self.messages["refuel"] = f"tank at {self.fuel:g}%"
            return
        cargo = await self._query("list_cargo", {})
        if cargo is None:
            self.messages["refuel"] = "cargo unreadable"
            return
        aboard: dict[object, tuple[float, str]] = {}
        for row in _rows(cargo.get("items")):
            name, kind = str(row.get("type_name") or "fuel"), row.get("type_id")
            if row.get("is_fuel") and self.refuel_filter.lower() in name.lower():
                aboard[kind] = (
                    aboard.get(kind, (0.0, ""))[0] + _num(row.get("quantity")),
                    name,
                )
        if not aboard:
            self.messages["refuel"] = f"tank at {self.fuel:g}%: no fuel in cargo"
            return
        ready = [k for k in aboard if not self._waiting(("refuel", k))]
        if not ready:  # the last message says why
            return
        kind = max(ready, key=lambda k: aboard[k][0])
        name = aboard[kind][1]
        # No amount means as much as fits.
        ok, error = await self._send("refuel", "refuel", {"type_id": kind}, "ship")
        if ok:
            self._loaded = (kind, level)
            self.messages["refuel"] = f"refueled with {name} at {self.fuel:g}%"
        elif self.enabled["refuel"]:
            self._wait(("refuel", kind), REFUEL_RETRY_S)
            self.messages["refuel"] = f"could not refuel with {name}: {error}"

    async def _repair(self) -> None:
        """Run the repair units from below the chosen hull until it is whole."""
        look = ("repair", "look")
        if not self.enabled["repair"] or self._waiting(look):
            return
        self._wait(look, REPAIR_EVERY_S)
        hull = await self._read_hull()
        if hull is None:
            self.messages["repair"] = "hull unreadable"
            return
        if self._mending is False and hull >= self.repair_min:
            self.messages["repair"] = f"hull at {hull:g}%"
            return
        self._wait(look, REPAIR_WATCH_S)
        modules = await self._query("list_modules", {})
        if modules is None:
            self.messages["repair"] = "modules unavailable"
            return
        units = [
            m
            for m in _rows(modules.get("modules"))
            if m.get("online") and _name(m.get("group_name")) == "repairer"
        ]
        running = [m for m in units if m.get("active")]
        if not units:
            self._mending = False
            self.messages["repair"] = f"hull at {hull:g}%: no repair unit online"
            return
        # One left running, as by a restart, is seen through to the end.
        self._mending = hull < HULL_WHOLE and (
            bool(self._mending or running) or hull < self.repair_min
        )
        if not self._mending:
            self._mended = None
            self.messages["repair"] = f"hull at {hull:g}%"
            await self._switch_units(running, False)
            if running:  # look once more that they stopped
                self._mending = None
            return
        if _row(_shield(modules)).get("active"):  # the game refuses it sealed in
            self._mended = None
            self.messages["repair"] = f"hull at {hull:g}%: waiting for the shield"
            return
        if self._waiting(("repair", "stalled")):  # the last message says why
            await self._switch_units(running, False)
            return
        now = self.clock()
        if not running or self._mended is None or hull > self._mended[0]:
            self._mended = (hull, now)
        else:  # taking damage meanwhile is no reason to stop: any rise counts
            self._mended = (hull, self._mended[1])
        if now - self._mended[1] >= REPAIR_STALL_S:
            self._wait(("repair", "stalled"), REPAIR_RETRY_S)
            self._mended = None
            self.messages["repair"] = f"stopped at {hull:g}%: the hull is not rising"
            await self._switch_units(running, False)
            return
        self.messages["repair"] = f"repairing: hull at {hull:g}%"
        await self._switch_units([m for m in units if not m.get("active")], True)

    async def _switch_units(self, units: list[Row], on: bool) -> None:
        for unit in units:
            ok, error = await self._send(
                "repair",
                "activate_module" if on else "deactivate_module",
                {"module_id": unit["module_id"]},
                "ship",
            )
            if not self.enabled["repair"]:  # a refusal repeating will not fix
                return
            if not ok:  # the next look tells whether it was done all the same
                what = "start" if on else "stop"
                self.messages["repair"] = f"could not {what} the repair unit: {error}"

    # Proximity alarm

    def _watching(self) -> bool:
        # Mining watches for threats even when the audible alarm is off.
        mining = self.enabled["mine"] and self.enabled["stop_on_alarm"]
        return self.enabled["alarm"] or mining or self.enabled["cycle"]

    def _near(self) -> tuple[str, Row]:
        kinds: Row = {"category_ids": [SHIPS, ENTITIES]}
        return "list_nearby", {**kinds, "distance": self.alarm_radius_m}

    async def _watch(self) -> None:
        if not self._watching():
            self._threats = []
            self.alarm = {"state": "off", "threats": []}
            return
        targets = await self._query("list_targets", {})
        threats: list[Row] = []
        if targets is not None:
            for key in ("attacking_me", "targeted_by"):
                for raw in cast(list[object], targets.get(key) or []):
                    row = _row(raw) or {"ball_id": raw}  # the game lists ball ids
                    name = row.get("type_name") or row.get("name") or ""
                    threats.append(
                        {
                            "name": str(name),
                            "why": key,
                            "distance_m": None,
                            "ball": str(row.get("ball_id") or ""),
                        }
                    )
        near, complete = await self._hostiles()
        names = {t["ball"]: t["name"] for t in near}
        for threat in threats:
            known = names.get(threat["ball"], "unknown ship")
            threat["name"] = threat["name"] or known
        threats += near
        if threats:
            state = "alert"
        elif targets is None or not complete:
            state = "unknown"
        else:
            state = "clear"
        self._threats = threats
        shown = [{k: t[k] for k in ("name", "why", "distance_m")} for t in threats[:8]]
        self.alarm = {"state": state, "threats": shown}

    def pointed(self) -> dict[str, bool]:
        """Threats worth a line in the game, and whether each one aims at you."""
        found: dict[str, bool] = {}
        for threat in self._threats if self.alarm_lines else []:
            if ball := threat.get("ball"):
                found[str(ball)] = found.get(str(ball), False) or (
                    threat["why"] != "near"
                )
        return dict(sorted(found.items(), key=lambda item: not item[1]))

    def tell_lines(self, message: str) -> None:
        self.messages["alarm_lines"] = message

    async def _hostiles(self) -> tuple[list[Row], bool]:
        """Ships that are not yours and NPC drones in range, and if all were read.

        Rocks, ore chunks, wrecks, cargo, sites and structures never count.
        """
        listed = await self._query(*self._near())
        if listed is None:
            return [], False
        owned: Row | None = None
        if any(o.get("category_id") == SHIPS for o in _rows(listed.get("objects"))):
            only: Row = {"category_ids": [SHIPS], "mine": True}
            owned = await self._query(
                "list_nearby", {**only, "distance": self.alarm_radius_m}
            )
        # Without your own list every ship counts: a false alarm beats silence.
        mine = {str(o.get("ball_id")) for o in _rows(_row(owned).get("objects"))}
        threats: list[Row] = []
        for o in _rows(listed.get("objects")):
            category, group = o.get("category_id"), _name(o.get("group_name"))
            ship = (
                category == SHIPS
                and str(o.get("ball_id")) not in mine
                and not o.get("static")
                and "wreck" not in group
            )
            if ship or (category == ENTITIES and "drone" in group):
                threats.append(
                    {
                        "name": str(o.get("type_name") or "unknown"),
                        "why": "near",
                        "distance_m": round(_num(o.get("distance"))),
                        "npc": category == ENTITIES,
                        "ball": str(o.get("ball_id")),
                    }
                )
        return threats, not listed.get("truncated")

    # Mining

    async def _release(self, why: str, only: int | None = None) -> bool:
        """Stop the held lasers, or one of them. False while one is still held."""
        released = True
        for module_id in list(self.beams):
            if only not in (None, module_id):
                continue
            reply = await self._act("stop_mining", {"module_id": module_id}, "industry")
            inner = _row(reply.get("result"))
            ok = bool(reply.get("ok")) and inner.get("ok") is not False
            error = str(inner.get("error") or reply.get("error") or "")
            if ok or "not_firing" in error or "unknown_module" in error:
                del self.beams[module_id]
                self.messages["mine"] = why
            else:  # keep holding the handle so the next step retries
                released = False
                self.messages["mine"] = f"could not stop the laser ({why}); retrying"
        return released

    async def _halt(self, why: str) -> None:
        if await self._release(why):
            self.messages["mine"] = why

    async def _mine(self) -> None:
        if not self._on("mine"):
            if self.beams:
                await self._release("stopped")
            return
        if (
            not self.enabled["cycle"]  # the cycle answers threats with the shield
            and self.enabled["stop_on_alarm"]
            and self._dangers()  # an NPC keeping its distance does not count
        ):
            await self._halt("paused: proximity alarm")
            return
        if self.held:
            await self._halt(self.held)
            return
        modules = await self._query("list_modules", {})
        if modules is None:
            self.messages["mine"] = "modules unavailable"
            return
        lasers = [
            m
            for m in _rows(modules.get("modules"))
            if m.get("online")
            and type(m.get("module_id")) is int
            and (
                m.get("group_name") == "Extractor"
                or "laser" in _name(m.get("type_name"))
            )
        ][:MAX_LASERS]
        # An offline or unfitted laser fires nothing, so there is nothing to hold.
        online = {m["module_id"] for m in lasers}
        self.beams = {k: v for k, v in self.beams.items() if k in online}
        if not lasers:
            self.messages["mine"] = "no online mining laser"
            return

        states: dict[int, Row] = {}
        for laser in lasers:
            module_id = cast(int, laser["module_id"])
            state = await self._query(
                "get_beam_state",
                {"module_id": module_id, "failures_since": self._failure_seq or 0},
            )
            if state is None:
                self.messages["mine"] = "laser state unavailable"
                return
            states[module_id] = state
        # The first read only sets the cursor: older failures are not ours.
        first = self._failure_seq is None
        self._failure_seq = max(int(_num(s.get("last_seq"))) for s in states.values())

        cargo = await self._query("list_cargo", {})
        full = self._no_room("mine", cargo)
        if full:
            await self._halt(full)
            if self.enabled["cycle"] and "unreadable" not in full:
                self._end_cycle("cargo full")
            return
        containers = _rows(cargo.get("containers")) if cargo else []
        if containers and sum(_num(c.get("free")) for c in containers) < 0.5:
            if await self._release("cargo full"):
                self._off("mine", "cargo full")
                self.messages["mine"] = "turned off: cargo full"
            return

        contacts = await self._overview(OVERVIEW)
        notes: list[str] = []
        dead = 0
        for laser in lasers:
            module_id = cast(int, laser["module_id"])
            state = states[module_id]
            failures = [] if first else _rows(state.get("failures"))
            failures = [f for f in failures if f.get("module_id") in (None, module_id)]
            note, unusable = await self._drive(laser, state, failures, contacts, cargo)
            notes.append(note)
            dead += unusable
            if not self._on("mine"):  # a refusal that repeating will not fix
                await self._release(self.messages.get("mine", "stopped"))
                return
        text = (
            notes[0]
            if len(notes) == 1
            else " | ".join(f"laser {i}: {n}" for i, n in enumerate(notes, 1))
        )
        if dead == len(lasers) and await self._release(text):
            self._off("mine", text)
            text = f"turned off: {text}"
        self.messages["mine"] = text

    async def _drive(
        self,
        laser: Row,
        state: Row,
        failures: list[Row],
        contacts: list[Contact] | None,
        cargo: Row | None,
    ) -> tuple[str, bool]:
        """Advance one laser: what it is doing, and whether it can no longer fire."""
        module_id = cast(int, laser["module_id"])
        reasons = [str(f.get("reason")) for f in failures]

        async def stop(why: str) -> str:
            ok = await self._release(why, module_id)
            return why if ok else self.messages["mine"]

        charged = await self._reload(laser, "NoCharges" in reasons)
        if charged:
            note, unusable = charged
            if module_id in self.beams:
                note = await stop(note)
            return note, unusable

        heat = _row(state.get("heat"))
        if heat.get("overheated") or "TooHot" in reasons:
            self._mine_wait[module_id] = (
                self.clock() + _num(heat.get("release_in_s")) + 10
            )
            note = self._heat_note(state, failures, cargo)
            if module_id in self.beams:
                await stop(note)
            return note, False

        if state.get("stopping"):
            return "releasing the laser", False
        beam = self.beams.get(module_id)
        if state.get("firing"):
            if beam is None:
                return "laser already held by you; not touching it", False
            struck = str(state.get("hit_ball_id") or "")
            if struck.isdigit() and any(
                c.ball == int(struck)
                and not (
                    "asteroid" in (g := c.group.lower())
                    or "regolith" in g
                    or g == CUTTABLE
                )
                for c in contacts or []
            ):
                self._wait(("rock", beam.target), 300)
                return await stop(
                    "beam was touching something that is not a rock"
                ), False
            beam.misses = 0 if state.get("hitting") else beam.misses + 1
            gone = contacts is not None and all(c.ball != beam.target for c in contacts)
            if "MiningLaserTooWeak" not in reasons and not gone:
                if "NotEnoughEnergy" in reasons:
                    self._mine_wait[module_id] = self.clock() + 15
                    return await stop("waiting for capacitor"), False
                if beam.misses < MISS_LIMIT:
                    return "mining", False
                if beam.face < len(FACES):
                    x, y, z = FACES[beam.face]
                    ok, _error = await self._send(
                        "mine",
                        "aim_mining",
                        {"module_id": module_id, "x": x, "y": y, "z": z},
                        "industry",
                    )
                    if ok:
                        beam.face += 1
                        beam.misses = 0
                        return f"trying another face ({beam.face}/{len(FACES)})", False
            self._wait(("rock", beam.target), 300)
            return await stop("rock exhausted or out of the beam"), False

        self.beams.pop(module_id, None)
        if self._mine_wait.get(module_id, 0.0) > self.clock():
            return "waiting", False
        if contacts is None:
            return "waiting for a fresh overview", False
        return await self._fire(module_id, _num(state.get("range")), contacts), False

    async def _fire(self, module_id: int, reach: float, contacts: list[Contact]) -> str:
        reach = reach or LOOT_RANGE_M
        wanted = self.mine_filter.lower()
        rocks = sorted(
            (
                c
                for c in contacts
                if ("asteroid" in c.group.lower() or c.group.lower() == CUTTABLE)
                and c.distance <= reach
                and wanted in c.name.lower()
                and not self._waiting(("rock", c.ball))
            ),
            key=lambda c: c.distance,
        )
        if not rocks:
            return "nothing to mine in laser range"
        # Spread two lasers over two rocks when there are two.
        taken = {beam.target for beam in self.beams.values()}
        rocks = [c for c in rocks if c.ball not in taken] or rocks
        rock, preferred = rocks[0], ""
        material = self.mine_material.lower()
        if material:
            near = rocks[:ANALYZED]
            shares = {c.ball: await self._share(c.ball, material) for c in near}
            best = max(near, key=lambda c: shares[c.ball])
            if shares[best.ball] > 0:
                rock = best
                preferred = f", {self.mine_material} {shares[best.ball]:.0%}"
            else:
                preferred = f", no analyzed rock shows {self.mine_material}"
        ok, error = await self._send(
            "mine",
            "start_mining",
            {"module_id": module_id, "ball_id": rock.ball},
            "industry",
        )
        if ok:
            self.beams[module_id] = Beam(rock.ball)
            return f"mining {rock.name} at {rock.distance:.0f} m{preferred}"
        self._wait(("rock", rock.ball), 60)
        return f"could not mine {rock.name}: {error}"

    async def _share(self, ball: int, material: str) -> float:
        """Share of `material` in what you have analyzed of a rock, 0 if unknown."""
        key = (ball, material)
        cached = self._shares.get(key)
        if cached and self.clock() - cached[0] < 30:
            return cached[1]
        reply = await self._query("get_rock_analysis", {"ball_id": ball})
        share = sum(
            _num(m.get("share"))
            for m in _rows(_row(reply).get("materials"))
            if material in _name(m.get("material"))
            or material in _name(m.get("type_name"))
        )
        self._shares[key] = (self.clock(), share)
        return share

    async def _reload(self, laser: Row, failed: bool) -> tuple[str, bool] | None:
        """Load a lens into an empty laser. None when it can fire as it is."""
        module_id = cast(int, laser["module_id"])
        loaded = _row(laser.get("charge"))
        if loaded.get("type_id"):
            self._lens[module_id] = loaded["type_id"]
        empty = failed or ("charge" in laser and laser["charge"] is None)
        if not empty:
            self._loads.pop(module_id, None)
            return None
        if self._waiting(("load", module_id)):
            return "loading a lens or charge", False
        charges = await self._query("list_charges", {"module_id": module_id})
        if charges is None:
            # Unreadable, or a laser that takes none: only a NoCharges flash says so.
            return (
                ("no lens or charge, and charges unreadable", True) if failed else None
            )
        if charges.get("loaded") and not failed:
            return None
        stock = [
            c
            for c in _rows(charges.get("available"))
            if c.get("type_id") and c.get("count", c.get("quantity")) != 0
        ]
        if not stock:
            return "no lens or charge in cargo", True
        if self._loads.get(module_id, 0) >= 3:
            return "the lens or charge did not load", True
        last = self._lens.get(module_id)
        pick = next((c for c in stock if c["type_id"] == last), stock[0])
        self._loads[module_id] = self._loads.get(module_id, 0) + 1
        self._wait(("load", module_id), 10)
        ok, error = await self._send(
            "mine",
            "load_charge",
            {"module_id": module_id, "type_id": pick["type_id"]},
            "ship",
        )
        if not ok:
            return f"could not load a lens or charge: {error}", True
        name = pick.get("type_name") or pick.get("name") or "charge"
        return f"loading {name}", False

    def _heat_note(self, state: Row, failures: list[Row], cargo: Row | None) -> str:
        """Why the laser is hot. The room refills itself: no command fills it."""
        coolant = _row(state.get("coolant"))
        causes = {f.get("cause") for f in failures}
        if "no_room" in causes:
            return "overheated: no online Handling Room cools this laser"
        if coolant.get("units") != 0 and "coolant" not in causes:
            return "cooling down"
        if coolant.get("refills_from") == "rack":
            return "overheated and coolant is empty: fill the Charge Rack's coolant bay"
        aboard = any(
            "coolant" in _name(i.get("type_name"))
            for i in _rows(_row(cargo).get("items"))
        )
        if not aboard:
            return "overheated and coolant is empty: no Coolant in cargo"
        return "overheated; the coolant tank is refilling from cargo"

    def _loot(self) -> tuple[str, Row]:
        """Only what can be looted, unless mining reads the whole overview anyway."""
        return OVERVIEW if self._on("mine") else LOOTABLE

    async def _collect(self) -> None:
        """Open containers with loot; reel in mined pieces with take."""
        if not self._on("collect"):
            return
        if held := self._held_now():
            self.messages["collect"] = held
            return
        full = self._no_room("collect", await self._query("list_cargo", {}))
        if full:
            self.messages["collect"] = full
            if "unreadable" not in full:
                self._left = 0  # no room: nothing more to wait for
            return
        await self._read([self._loot(), PIECES])
        contacts = await self._overview(self._loot())
        pieces = await self._query(*PIECES)
        if contacts is None and pieces is None:
            self.messages["collect"] = "surroundings unavailable"
            return
        found = [
            (c.distance, "loot", c.ball, c.name)
            for c in contacts or []
            if c.lootable and c.distance <= LOOT_RANGE_M
        ]
        # Salvage, and everything among the rocks but the rocks themselves.
        found += [
            (_num(o.get("distance")), "take", int(str(o.get("ball_id"))), name)
            for o in _rows(_row(pieces).get("objects"))
            if _name(o.get("group_name")) not in ("asteroid", CUTTABLE)
            and str(o.get("ball_id")).isdigit()
            and (name := str(o.get("type_name") or "piece"))
        ]
        found = [f for f in found if self._tries.get((f[1], f[2]), 0) < TAKE_TRIES]
        # Half a reading cannot say that nothing is left.
        complete = contacts is not None and pieces is not None
        self._left = len(found) if found or complete else None
        if not found:
            self.messages["collect"] = "nothing to collect within 2.5 km"
            return
        ready = sorted(f for f in found if not self._waiting((f[1], f[2])))
        if not ready:
            return
        _, command, ball, name = ready[0]
        self._wait((command, ball), 30)
        self._tries[command, ball] = self._tries.get((command, ball), 0) + 1
        ok, error = await self._send("collect", command, {"ball_id": ball}, "cargo")
        if ok:
            self.messages["collect"] = f"collected {name}"
            self._refining = None  # it may be ore: look again before saying done
            self._epoch += 1
        elif self._on("collect"):
            if "not_takeable" in error:
                self._tries[command, ball] = TAKE_TRIES
                self._wait((command, ball), 3600)
            self.messages["collect"] = f"could not collect {name}: {error}"

    # Industry: the queue first, then stock rules, then refining

    async def _industry(self) -> None:
        features = ("queue", "stock", "refine", "care")
        active = any(self._on(f) for f in features)
        if active and (held := self._held_now()):
            for feature in features[:-1]:
                if self._on(feature):
                    self.messages[feature] = held
            active = self._on("care")  # medicine is printed whatever the hull
        else:
            held = ""
        if not self._industry_due():
            return
        self._industry_at = self.clock()
        epoch = self._epoch
        if self.clock() >= self._facilities_until:
            self._facilities = None
        if self._facilities and not any(
            m.get("online") and not m.get("job")
            for m in _rows(self._facilities.get("modules"))
        ):
            return  # all at work, and none is done yet
        calls: list[tuple[str, Row]] = []
        if self._facilities is None:
            calls.append(("list_industry", {}))
        if active:  # collecting needs no look at the cargo
            calls.append(("list_cargo", {}))
        if not calls:
            return
        read = await self._ask(calls)
        industry = self._facilities or read.get("list_industry")
        holds = read.get("list_cargo")
        if "list_industry" in read and industry is not None:
            self._facilities = industry
            self._facilities_until = self.clock() + _undisturbed(industry)
        if industry is None and not active:  # the game may be closed: ask less often
            self._industry_at += FACILITIES_S - INDUSTRY_EVERY_S
        if industry is None or (active and holds is None):
            for feature in features:
                if self._on(feature):
                    self.messages[feature] = "industry or cargo unreadable"
            return
        modules = [
            m for m in _rows(industry.get("modules")) if type(m.get("module_id")) is int
        ]
        if not active or holds is None:
            if self._on("queue"):
                self._account(modules)
            await self._deliver(modules)
            return
        have: dict[str, float] = {}
        for item in _rows(holds.get("items")):
            key = _name(item.get("type_name"))
            have[key] = have.get(key, 0.0) + _num(item.get("quantity"))

        if self._on("queue"):
            self._account(modules)

        allowed: set[str] = set()
        for feature in features:
            if not self._on(feature) or (held and feature != "care"):
                continue
            full = "" if feature == "care" else self._no_room(feature, holds)
            if full:
                self.messages[feature] = full
            else:
                allowed.add(feature)
        processors = {
            m["module_id"]
            for m in modules
            if m.get("kind") == "processor" and m.get("online")
        }
        busy = any(m.get("job") for m in modules if m["module_id"] in processors)
        if "refine" not in allowed:
            if epoch == self._epoch:
                self._refining = False if self._on("refine") else None
        elif busy:
            self._refining = True
        if await self._deliver(modules) or not allowed:
            return

        idle = [m for m in modules if m.get("online") and not m.get("job")]
        making = (
            ("care" in allowed and self._short)
            or ("queue" in allowed and self._queued())
            or ("stock" in allowed and self._understocked(modules, have))
        )
        wanted = [
            m
            for m in modules
            if m.get("online")
            and (making or ("refine" in allowed and m["module_id"] in processors))
        ]
        cargo: dict[object, float] = {**countable(_rows(holds.get("items")))}
        found = await self._recipes(wanted, idle, cargo)
        if found is None:  # more to read: let the next step watch in between
            self._industry_at = -math.inf
            return
        recipes, missing = found
        unread = bool(missing & processors)

        if "care" in allowed:
            care = [{"item": n, "keep": self.care_keep} for n in CONSUMABLES]
            if await self._restock(modules, idle, recipes, have, care, "care"):
                return
        if "queue" in allowed and await self._produce(modules, idle, recipes):
            return
        if "stock" in allowed and await self._restock(
            modules, idle, recipes, have, self.rules, "stock"
        ):
            return
        if "refine" in allowed:
            started = await self._refine(idle, recipes)
            if not busy and not unread and epoch == self._epoch:
                # Something startable keeps the shield up, unless it keeps failing.
                self._refining = started and self._refused < 3

    async def _deliver(self, modules: list[Row]) -> bool:
        """Collect one finished job, whoever started it.

        No switch, cargo limit or hull threshold holds this back: what is done
        would only block its facility.
        """
        for module in modules:
            key = ("collect", module["module_id"])
            if _row(module.get("job")).get("state") != "ready" or self._waiting(key):
                continue
            self._wait(key, 15)
            ok, error = await self._send(
                "deliver",
                "collect_output",
                {"module_id": module["module_id"]},
                "industry",
            )
            if not ok:
                self._wait(key, COLLECT_RETRY_S)
            self.messages["deliver"] = (
                f"collected from {module.get('name')}"
                if ok
                else f"collect failed: {error}"
            )
            return True
        return False

    def _may(self, feature: str) -> bool:
        """Whether to send now: switches and hull can change during a slow read."""
        return self._on(feature) and (feature == "care" or not self._held_now())

    async def _ask(self, calls: list[tuple[str, Row]]) -> dict[str, Row | None]:
        """Read for the industry work, apart from what the steps read and share."""
        state = await (self.ports.slow or self.ports.read)(calls)
        commands = _row(state.get("commands"))
        read: dict[str, Row | None] = {}
        for name, _ in calls:
            reply = _row(commands.get(name))
            good = state.get("available") and reply.get("ok")
            read[name] = _row(reply.get("result")) if good else None
        return read

    def _industry_due(self) -> bool:
        return self.clock() - self._industry_at >= INDUSTRY_EVERY_S

    def _queued(self) -> bool:
        return any(
            not j.get("done")
            and not j.get("paused")
            and _num(j.get("ordered")) < _num(j["quantity"])
            for j in self.jobs
        )

    def _understocked(self, modules: list[Row], have: dict[str, float]) -> bool:
        return any(
            have.get(name, 0.0) + _coming(modules, _named(name)) < _num(rule["keep"])
            for rule in self.rules
            if (name := _name(rule["item"]))
        )

    async def _recipes(
        self, modules: list[Row], idle: list[Row], cargo: dict[object, float]
    ) -> tuple[list[tuple[Row, Row]], set[object]] | None:
        """Recipes of these facilities, and the facilities that could not be read.

        Read again only where a job could start and the last reading may be
        wrong. None when some are left for the next step, so that a slow
        reading never keeps the alarm or the laser unwatched for long.
        """
        shielded = self.phase == "shielded"
        now = self.clock()

        def current(module: Row) -> bool:
            last = self._listings.get(module["module_id"])
            if last is None:
                return False
            if module not in idle:  # cannot start: only explains what is missing
                return True
            if shielded and last.cargo != cargo:
                return False
            if last.wrong and not self._waiting(("reread", module["module_id"])):
                return False
            # The shield waits on this answer, so ask again sooner.
            return now - last.read_at < (10.0 if shielded else RECIPES_S)

        due = [m for m in modules if not current(m)] if idle else []
        missing: set[object] = set()
        for count, module in enumerate(due):
            if count and self._watching() and not shielded:
                return None
            ident = module["module_id"]
            listed = None
            if not self._waiting(("recipes", ident)):
                calls: list[tuple[str, Row]] = [("list_recipes", {"module_id": ident})]
                listed = (await self._ask(calls))["list_recipes"]
                if listed is None:
                    self._wait(("recipes", ident), RECIPES_RETRY_S)
            if listed is None:
                missing.add(ident)
                self._listings.pop(ident, None)
                continue
            if ident in self._listings and self._listings[ident].wrong:
                self._wait(("reread", ident), REFUSED_S)
            self._listings[ident] = Listing(cargo, now, _rows(listed.get("recipes")))
        return [
            (m, recount(r, last.cargo, cargo))
            for m in modules
            if (last := self._listings.get(m["module_id"]))
            for r in last.recipes
        ], missing

    async def _start(
        self, feature: str, module: Row, recipe: Row, wanted_runs: int
    ) -> int | None:
        """Runs started, 0 when the game refused, None when nothing was sent."""
        key = ("start", module["module_id"], recipe.get("recipe_id"))
        if self._waiting(key) or not self._may(feature):
            return None
        covered = int(_num(recipe.get("runs_covered")))
        limit = int(_num(recipe.get("max_runs"))) or covered
        most = MAX_RUNS
        if feature == "queue" and (each := _num(recipe.get("run_seconds"))):
            most = max(most, int(QUEUE_JOB_S / each))
        runs = max(1, min(wanted_runs, covered, limit, most))
        self._wait(key, 30)
        ok, error = await self._send(
            feature,
            "start_job",
            {
                "module_id": module["module_id"],
                "recipe_id": recipe.get("recipe_id"),
                "runs": runs,
            },
            "industry",
        )
        said_no = error.startswith("game refused")
        unsure = not said_no and any(
            w in error.lower() for w in ("timeout", "unavailable")
        )
        if not ok and unsure:  # the game may have started it all the same
            now = _row((await self._ask([("list_industry", {})]))["list_industry"])
            ok = any(
                m.get("module_id") == module["module_id"]
                and _row(m.get("job")).get("recipe_id") == recipe.get("recipe_id")
                for m in _rows(now.get("modules"))
            )
        listing = self._listings.get(module["module_id"])
        if listing and not ok and not unsure:
            listing.wrong = True  # the game knows better than the recount: ask again
        if self._on(feature):
            what = f"{recipe.get('name')} x{runs} on {module.get('name')}"
            self.messages[feature] = (
                f"started {what}" if ok else f"could not start {what}: {error}"
            )
        return runs if ok else 0

    async def _refine(self, idle: list[Row], recipes: list[tuple[Row, Row]]) -> bool:
        """Start one refining job. True while there is ore it could still run."""
        wanted = self.refine_filter.lower()
        for module in idle:
            options = [
                r
                for m, r in recipes
                if m is module
                and r.get("kind") in ("refine", "refining")
                and _num(r.get("runs_covered")) > 0
                and wanted in _name(r.get("name"))
            ]
            if not options:
                continue
            best = max(options, key=lambda r: _num(r.get("runs_covered")))
            runs = await self._start("refine", module, best, MAX_RUNS)
            if runs is not None:
                self._refused = 0 if runs else self._refused + 1
                return True
            return True  # waiting before asking again
        if idle:
            suffix = f" matching '{self.refine_filter}'" if wanted else ""
            self.messages["refine"] = f"no ore to refine{suffix}"
        return False

    # Production queue

    def _account(self, modules: list[Row]) -> None:
        """Count what the started jobs make, and close the entries that are in."""
        changed = False
        jobs = {m["module_id"]: _row(m.get("job")) for m in modules}
        for entry in self.jobs:
            name = _name(entry.get("item"))
            pending = _row(entry.pop("pending", None))
            if pending:
                # The job itself says what it makes: the game may start fewer runs.
                made = sum(
                    _num(o.get("quantity"))
                    for o in _rows(
                        _row(jobs.get(pending.get("module_id"))).get("makes")
                    )
                    if _name(o.get("type_name")) == name
                )
                entry["ordered"] = _num(entry.get("ordered")) + (
                    made or _num(pending.get("expected"))
                )
                changed = True
            if entry.get("done") or _num(entry.get("ordered")) < _num(
                entry["quantity"]
            ):
                continue
            making = any(
                _name(o.get("type_name")) == name
                for job in jobs.values()
                for o in _rows(job.get("makes"))
            )
            entry["status"] = "collecting" if making else "done"
            if not making:
                entry["done"] = changed = True
        if changed:
            self._save()

    async def _produce(
        self, modules: list[Row], idle: list[Row], recipes: list[tuple[Row, Row]]
    ) -> bool:
        """Send at most one job towards the first queue entry that can move."""
        busy = False
        for entry in self.jobs:
            if entry.get("done") or entry.get("paused"):
                continue
            busy = True
            left = _num(entry["quantity"]) - _num(entry.get("ordered"))
            if left <= 0:
                continue
            name = _name(entry["item"])
            action, reason = self._plan(name, left, modules, idle, recipes, set())
            if not action:
                entry["status"] = reason
                continue
            module, recipe, runs = action
            sent = await self._start("queue", module, recipe, runs)
            if sent is None:
                continue
            # Pausing replaces the entry, and may have happened meanwhile.
            entry = next((j for j in self.jobs if j["id"] == entry["id"]), entry)
            entry["status"] = (
                f"making {recipe.get('name')}" if sent else "the game refused the job"
            )
            per_run = sum(
                _num(o.get("per_run"))
                for o in _rows(recipe.get("outputs_per_run"))
                if _name(o.get("name") or o.get("type_name")) == name
            )
            if sent and per_run:  # an input job does not count towards the entry
                entry["pending"] = {
                    "module_id": module["module_id"],
                    "expected": per_run * sent,
                }
                self._save()  # a restart must not make it twice
            return True
        if not busy:
            self.messages["queue"] = "the queue is empty"
        return False

    async def _restock(
        self,
        modules: list[Row],
        idle: list[Row],
        recipes: list[tuple[Row, Row]],
        have: dict[str, float],
        rules: list[Row],
        feature: str,
    ) -> bool:
        """Send at most one job towards the first rule that is short."""
        for rule in rules:
            item = cast(str, rule["item"])
            name, keep = _name(item), _num(rule["keep"])
            held = have.get(name, 0.0)
            coming = _coming(modules, _named(name))
            short = keep - held - coming
            if short <= 0:
                self.stock_status[item] = (
                    f"ok: {held:g}" if held >= keep else f"{held:g}, {coming:g} in jobs"
                )
                continue
            action, reason = self._plan(name, short, modules, idle, recipes, set())
            if action:
                module, recipe, runs = action
                self.stock_status[item] = (
                    f"{held:g}/{keep:g}: making {recipe.get('name')}"
                )
                if await self._start(feature, module, recipe, runs) is not None:
                    return True
            else:
                self.stock_status[item] = f"{held:g}/{keep:g}: {reason}"
        return False

    def _plan(
        self,
        item: object,
        quantity: float,
        modules: list[Row],
        idle: list[Row],
        recipes: list[tuple[Row, Row]],
        seen: set[object],
    ) -> tuple[tuple[Row, Row, int] | None, str]:
        """Next job towards `item` (a name or type ID), descending into inputs."""
        if item in seen or len(seen) > 4:
            return None, "no way to make it"
        seen = seen | {item}

        def matches(row: Row) -> bool:
            if isinstance(item, str):
                return _name(row.get("name") or row.get("type_name")) == item
            return row.get("type_id") == item

        # Callers already took off what is coming of an item given by name.
        coming = 0.0 if isinstance(item, str) else _coming(modules, matches)
        quantity -= coming
        if coming and quantity <= 0:
            return None, "waiting for a running job"
        producers = [
            (m, r, o)
            for m, r in recipes
            for o in _rows(r.get("outputs_per_run"))
            if matches(o) and _num(o.get("per_run")) > 0
        ]
        if not producers:
            return None, "no recipe for it" if isinstance(item, str) else "not on board"
        if action := self._assign(quantity, producers, idle, recipes):
            return action, ""
        reason = "waiting for a free facility"
        for _module, recipe, output in producers:
            if _num(recipe.get("runs_covered")) > 0:
                continue
            runs = math.ceil(quantity / _num(output.get("per_run")))
            for entry in _rows(recipe.get("inputs_per_run")):
                short = _num(entry.get("per_run")) * runs - _num(entry.get("you_have"))
                if short <= 0:
                    continue
                choices = [entry.get("type_id")] if entry.get("type_id") else []
                choices += [
                    q.get("type_id") for q in _rows(entry.get("qualifying_types"))
                ]
                # The game counts a single type: keep to the one being made.
                choices.sort(key=lambda c: not _coming(modules, _of_type(c)))
                for choice in choices:
                    action, why = self._plan(
                        choice, short, modules, idle, recipes, seen
                    )
                    if action:
                        return action, ""
                    if why.startswith("waiting"):
                        reason = why
                        break
                else:
                    reason = f"missing {entry.get('name') or 'input'}"
        return None, "waiting for a running job" if coming else reason

    def _assign(
        self,
        quantity: float,
        producers: list[tuple[Row, Row, Row]],
        idle: list[Row],
        recipes: list[tuple[Row, Row]],
    ) -> tuple[Row, Row, int] | None:
        """The facility to start now, and its share of the runs.

        One job starts per step, so the other free facilities take what is left
        in the next ones. Facilities differ in how many runs a job may have.
        """
        ready = [
            (m, r, math.ceil(quantity / _num(o.get("per_run"))))
            for m, r, o in producers
            if m in idle and _num(r.get("runs_covered")) > 0
        ]
        # One that has just refused leaves the work to another.
        ready = [
            (m, r, runs)
            for m, r, runs in ready
            if not self._waiting(("start", m["module_id"], r.get("recipe_id")))
        ] or ready
        if not ready:
            return None

        def fitting(recipe: Row, runs: int) -> int:
            return min(runs, int(_num(recipe.get("max_runs"))) or runs)

        # The one that takes most at once, then the fastest, then the one that
        # can make the fewest other things.
        module, recipe, runs = min(
            ready,
            key=lambda c: (
                -fitting(c[1], c[2]),
                _num(c[1].get("run_seconds")),
                sum(m is c[0] for m, _ in recipes),
            ),
        )
        runs = min(runs, int(_num(recipe.get("runs_covered"))))
        worth = int(runs * _num(recipe.get("run_seconds")) // SHARE_S)
        shares = min(len({m["module_id"] for m, _, _ in ready}), max(1, worth))
        return module, recipe, math.ceil(runs / shares)
