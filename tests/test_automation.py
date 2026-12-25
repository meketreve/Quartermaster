import asyncio
from pathlib import Path
from typing import cast

import pytest

from quartermaster.automation import Automation, Contact, Ports, recount
from quartermaster.protocol import Row

LASER = 7
ROCK = Contact(901, "Spar", "Asteroid", 50.0, False)


class Game:
    """The few Ghost replies the automations read, shaped as the live client sends them."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sent: list[tuple[str, Row, str]] = []
        self.frames: list[list[str]] = []  # the commands of each reading
        self.contacts: list[Contact] | None = [ROCK]
        self.modules: list[Row] = []
        self.cargo: list[Row] = []
        self.free = 500.0
        self.recipes: dict[int, list[Row]] = {}
        self.beam: Row = {
            "firing": False,
            "hitting": None,
            "range": 1000,
            "last_seq": 0,
        }
        self.targets: Row = {"attacking_me": [], "targeted_by": []}
        self.nearby: list[Row] | None = []
        self.refuse: set[str] = set()
        self.lasers: list[Row] = [
            {"module_id": LASER, "online": True, "group_name": "Extractor"}
        ]
        self.vitals: Row | None = {"hull_hp": 1000, "hull_damage": 0}
        self.charges: Row = {"loaded": None, "available": []}
        self.analysis: dict[int, list[Row]] = {}

    async def read(self, calls: list[tuple[str, Row]]) -> dict[str, object]:
        replies: dict[str, object] = {}
        self.frames.append([name for name, _ in calls])
        for name, args in calls:
            if name == "list_overview":
                if self.contacts is None:
                    replies[name] = {"ok": False, "error": "not in space"}
                    continue
                seen = [
                    {
                        "ball_id": str(c.ball),
                        "type_name": c.name,
                        "group_name": c.group,
                        "distance": c.distance,
                        "lootable": c.lootable,
                    }
                    for c in self.contacts
                ]
                replies[name] = {"ok": True, "result": {"objects": seen}}
                continue
            if name == "list_nearby":
                if self.nearby is None:
                    replies[name] = {"ok": False, "error": "not in space"}
                    continue
                wanted = cast(list[int], args["category_ids"])
                objects = [
                    o
                    for o in self.nearby
                    if o["category_id"] in wanted
                    and cast(float, o["distance"]) <= cast(int, args["distance"])
                    and (not args.get("mine") or o.get("owned"))
                ]
                found = {"ok": True, "result": {"objects": objects}}
                replies[name] = found
                continue
            result: object = {
                "list_industry": {"modules": self.modules},
                "list_cargo": {
                    "items": self.cargo,
                    "containers": [{"capacity": 1000.0, "free": self.free}],
                },
                "list_recipes": {
                    "recipes": self.recipes.get(cast(int, args.get("module_id")), [])
                },
                "list_modules": {"modules": self.lasers},
                "get_vitals": self.vitals,
                "list_charges": self.charges,
                "get_rock_analysis": {
                    "materials": self.analysis.get(cast(int, args.get("ball_id")), [])
                },
                "get_beam_state": self.beam,
                "list_targets": self.targets,
            }[name]
            replies[name] = {"ok": result is not None, "result": result}
        return {"available": True, "commands": replies}

    async def act(self, command: str, args: Row, scope: str) -> dict[str, object]:
        self.sent.append((command, args, scope))
        if command in self.refuse:
            return {
                "ok": False,
                "result": {"ok": False, "error": "game refused this command"},
            }
        return {"ok": True, "result": {"ok": True}}

    def automation(self, store: Path | None = None) -> Automation:
        ports = Ports(self.read, self.act)
        return Automation(ports, store, lambda: self.now)

    def commands(self) -> list[str]:
        return [command for command, _, _ in self.sent]


def run(auto: Automation, game: Game, steps: int = 1, seconds: float = 10) -> None:
    async def go() -> None:
        for _ in range(steps):
            game.now += seconds
            await auto.step()

    asyncio.run(go())


def configure(auto: Automation, body: Row) -> None:
    asyncio.run(auto.configure(body))


def facility(module_id: int, job: Row | None = None, kind: str = "printer") -> Row:
    return {
        "module_id": module_id,
        "name": f"f{module_id}",
        "kind": kind,
        "online": True,
        "job": job,
    }


def recipe(
    recipe_id: int,
    output: str,
    type_id: int,
    per_run: float,
    covered: int,
    kind: str = "print",
    inputs: list[Row] | None = None,
) -> Row:
    return {
        "recipe_id": recipe_id,
        "name": output,
        "kind": kind,
        "max_runs": 25,
        "runs_covered": covered,
        "outputs_per_run": [{"type_id": type_id, "name": output, "per_run": per_run}],
        "inputs_per_run": inputs or [],
    }


def test_everything_starts_off_and_settings_survive(tmp_path: Path) -> None:
    game = Game()
    store = tmp_path / "automation.json"
    auto = game.automation(store)
    configure(
        auto, {"mine": True, "refine": True, "rules": [{"item": "Fuel", "keep": 3}]}
    )
    again = game.automation(store)
    assert again.rules == [{"item": "Fuel", "keep": 3}]
    assert not again.enabled["mine"] and not again.enabled["refine"]
    run(again, game)
    assert game.sent == []


def test_ready_job_is_collected_after_the_ore_is_gone() -> None:
    game = Game()
    game.modules = [facility(1, {"state": "ready", "makes": []}, "processor")]
    game.recipes = {1: [recipe(5, "Metal", 10, 1, 0, "refine")]}
    auto = game.automation()
    configure(auto, {"refine": True})
    run(auto, game)
    assert game.commands() == ["collect_output"]


def test_refine_filter_never_falls_back_to_another_recipe() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(5, "Clinker", 10, 1, 4, "refine")]}
    auto = game.automation()
    configure(auto, {"refine": True, "refine_filter": "pyroxenite"})
    run(auto, game)
    assert game.sent == []
    configure(auto, {"refine_filter": "clink"})
    run(auto, game)
    assert game.sent[0][1] == {"module_id": 1, "recipe_id": 5, "runs": 4}


def test_stock_makes_only_what_is_short_counting_running_jobs() -> None:
    game = Game()
    making = {"state": "running", "makes": [{"type_name": "Fuel", "quantity": 4}]}
    game.modules = [facility(1), facility(2, making)]
    game.recipes = {1: [recipe(3, "Fuel", 20, 2, 25)]}
    game.cargo = [{"type_name": "Fuel", "quantity": 1}] * 2  # two stacks
    auto = game.automation()
    configure(auto, {"stock": True})
    configure(auto, {"rules": [{"item": "fuel", "keep": 6}]})
    run(auto, game)
    assert game.sent == []
    configure(auto, {"rules": [{"item": "Fuel", "keep": 11}]})
    run(auto, game)
    assert game.sent == [
        ("start_job", {"module_id": 1, "recipe_id": 3, "runs": 3}, "industry")
    ]


def test_stock_makes_the_missing_input_first() -> None:
    game = Game()
    game.modules = [facility(1), facility(2, kind="processor")]
    plate = {"type_id": 30, "name": "Metal", "per_run": 5, "you_have": 0}
    game.recipes = {
        1: [recipe(3, "Part", 20, 1, 0, inputs=[plate])],
        2: [recipe(4, "Metal", 30, 4, 9, "refine")],
    }
    auto = game.automation()
    configure(auto, {"stock": True, "refine": False})
    configure(auto, {"rules": [{"item": "Part", "keep": 2}]})
    run(auto, game)
    assert game.sent == [
        ("start_job", {"module_id": 2, "recipe_id": 4, "runs": 3}, "industry")
    ]


def test_mining_starts_watches_and_releases_the_beam() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    assert game.sent == [
        ("start_mining", {"module_id": LASER, "ball_id": ROCK.ball}, "industry")
    ]
    game.beam.update(firing=True, hitting=True)
    run(auto, game, steps=3)
    assert game.commands() == ["start_mining"]
    game.beam.update(hitting=False)
    run(auto, game, steps=21)  # every other face is tried before giving up
    assert game.commands() == ["start_mining", *["aim_mining"] * 6, "stop_mining"]
    game.beam.update(firing=False)
    run(auto, game)  # the spent rock is skipped for a while
    assert len(game.sent) == 8


def test_switching_mining_off_releases_the_beam() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    configure(auto, {"mine": False})
    assert game.commands() == ["start_mining", "stop_mining"]


def test_a_failed_release_is_retried() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    game.refuse = {"stop_mining"}
    configure(auto, {"mine": False})
    assert auto.status()["mining"]
    game.refuse = set()
    run(auto, game)
    assert not auto.status()["mining"]


def test_a_beam_you_hold_is_left_alone() -> None:
    game = Game()
    game.beam.update(firing=True, hitting=True)
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    assert game.sent == []


def test_full_cargo_and_overheating_stop_mining() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"cargo_limit": {"mine": 100}})
    configure(auto, {"mine": True})
    run(auto, game)
    game.beam.update(firing=True, heat={"overheated": True, "release_in_s": 30})
    run(auto, game)
    assert game.commands() == ["start_mining", "stop_mining"]
    game.beam.update(firing=False, heat={})
    run(auto, game)  # still cooling
    assert len(game.sent) == 2
    game.free = 0.1
    run(auto, game, seconds=60)
    assert not auto.enabled["mine"] and len(game.sent) == 2


def thing(ball: int, category: int, group: str, distance: float, **more: object) -> Row:
    return {
        "ball_id": str(ball),
        "category_id": category,
        "group_name": group,
        "type_name": group,
        "distance": distance,
        **more,
    }


INERT = [
    thing(1, 25, "Silicate Regoliths", 100.0),
    thing(2, 25, "Asteroid", 50.0),
    thing(3, 11, "Spawn Container", 500.0),
    thing(4, 11, "Conservator Structure", 800.0),
    thing(5, 2, "Cosmic Anomaly", 900.0),
    thing(6, 6, "Modular", 300.0, owned=True),
]


def test_alarm_ignores_inert_things_and_your_own_hulls() -> None:
    game = Game()
    game.nearby = list(INERT)
    auto = game.automation()
    configure(auto, {"alarm": True})
    run(auto, game)
    assert auto.alarm == {"state": "clear", "threats": []}


@pytest.mark.parametrize(
    "hostile",
    [thing(9, 6, "Modular", 3000.0), thing(9, 11, "Conservator Drone", 3000.0)],
)
def test_alarm_sounds_for_other_ships_and_drones(hostile: Row) -> None:
    game = Game()
    game.nearby = [*INERT, hostile]
    auto = game.automation()
    configure(auto, {"alarm": True, "mine": True})
    run(auto, game)
    assert auto.alarm["state"] == "alert"
    assert "start_mining" not in game.commands()


def test_unreadable_space_is_not_reported_clear() -> None:
    game = Game()
    game.nearby = None
    auto = game.automation()
    configure(auto, {"alarm": True})
    run(auto, game)
    assert auto.alarm["state"] == "unknown"


def test_collect_loots_each_container_once_per_cooldown() -> None:
    game = Game()
    game.contacts = [Contact(44, "Wreck", "Wreck", 100.0, True)]
    auto = game.automation()
    configure(auto, {"collect": True})
    run(auto, game, steps=2, seconds=5)
    assert game.sent == [("loot", {"ball_id": 44}, "cargo")]


def test_mining_guards_apply_without_the_audible_alarm() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    game.beam.update(firing=True, hitting=True)
    game.targets = {"targeted_by": [{"type_name": "Frigate"}], "attacking_me": []}
    run(auto, game)
    assert game.commands() == ["start_mining", "stop_mining"]


def test_beam_on_a_structure_is_released() -> None:
    game = Game()
    hull = Contact(77, "Assembly", "Modular", 300.0, False)
    game.contacts = [ROCK, hull]
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    game.beam.update(firing=True, hitting=True, hit_ball_id=str(hull.ball))
    run(auto, game)
    assert game.commands() == ["start_mining", "stop_mining"]


def test_overlay_opacity_is_saved_and_bounded(tmp_path: Path) -> None:
    store = tmp_path / "automation.json"
    auto = Game().automation(store)
    configure(auto, {"overlay_opacity": 60})
    assert Game().automation(store).status()["overlay_opacity"] == 60
    with pytest.raises(ValueError):
        configure(auto, {"overlay_opacity": 10})


def test_collect_takes_mined_pieces_but_not_the_rock() -> None:
    game = Game()
    game.nearby = [
        thing(2, 25, "Asteroid", 50.0),
        thing(7, 25, "Silicate Regoliths", 120.0),
        thing(8, 25, "Sulfide Regoliths", 4000.0),
    ]
    auto = game.automation()
    configure(auto, {"collect": True})
    run(auto, game, steps=2, seconds=5)
    assert game.sent == [("take", {"ball_id": 7}, "cargo")]


def test_cargo_limit_pauses_every_cargo_automation_until_there_is_room() -> None:
    game = Game()
    game.nearby = [thing(7, 25, "Silicate Regoliths", 120.0)]
    game.free = 50.0  # 95% of the 1000 m3 hold
    auto = game.automation()
    configure(auto, {"collect": True, "mine": True})
    run(auto, game)
    assert game.sent == []
    assert auto.messages["collect"] == "paused: cargo 95% full (limit 90%)"
    assert auto.enabled["mine"] and "paused" in auto.messages["mine"]
    game.free = 500.0
    run(auto, game)
    assert sorted(game.commands()) == ["start_mining", "take"]


def test_cargo_limit_is_saved_per_automation_and_bounded(tmp_path: Path) -> None:
    store = tmp_path / "automation.json"
    configure(Game().automation(store), {"cargo_limit": {"refine": 100}})
    saved = Game().automation(store)
    assert saved.cargo_limit["refine"] == 100 and saved.cargo_limit["mine"] == 90
    with pytest.raises(ValueError, match="cargo limits"):
        configure(saved, {"cargo_limit": {"mine": 5}})


def test_a_face_that_yields_again_stays_on_the_rock() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    game.beam.update(firing=True, hitting=False)
    run(auto, game, steps=3)
    assert game.sent[-1] == (
        "aim_mining",
        {"module_id": LASER, "x": 15.0, "y": 0.0, "z": 0.0},
        "industry",
    )
    game.beam.update(hitting=True)
    run(auto, game, steps=5)
    assert game.commands() == ["start_mining", "aim_mining"]


def test_two_lasers_take_two_rocks_and_both_are_released() -> None:
    game = Game()
    game.lasers.append({"module_id": 8, "online": True, "group_name": "Extractor"})
    game.contacts = [ROCK, Contact(902, "Ing", "Asteroid", 80.0, False)]
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    assert [(c, a["module_id"], a["ball_id"]) for c, a, _ in game.sent] == [
        ("start_mining", LASER, 901),
        ("start_mining", 8, 902),
    ]
    configure(auto, {"mine": False})
    assert game.commands()[2:] == ["stop_mining", "stop_mining"]


def test_a_preferred_material_beats_distance_only_when_analyzed() -> None:
    game = Game()
    game.contacts = [ROCK, Contact(902, "Ing", "Asteroid", 80.0, False)]
    game.analysis = {902: [{"material": "Palladium", "share": 0.4}]}
    auto = game.automation()
    configure(auto, {"mine": True, "mine_material": "palla"})
    run(auto, game)
    assert game.sent[0][1]["ball_id"] == 902
    configure(auto, {"mine": False, "mine_material": "gold"})
    configure(auto, {"mine": True})
    run(auto, game)
    assert game.sent[-1][1]["ball_id"] == 901
    assert "no analyzed rock shows gold" in auto.messages["mine"]


def test_an_empty_laser_is_reloaded_with_what_it_had() -> None:
    game = Game()
    game.lasers[0]["charge"] = {"type_id": 61, "count": 1}
    game.charges["available"] = [
        {"type_id": 60, "count": 2},
        {"type_id": 61, "count": 2},
    ]
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    game.lasers[0]["charge"] = None
    game.beam.update(firing=True, hitting=True)
    run(auto, game)
    assert game.sent[1:] == [
        ("load_charge", {"module_id": LASER, "type_id": 61}, "ship"),
        ("stop_mining", {"module_id": LASER}, "industry"),
    ]
    assert auto.enabled["mine"]


def test_no_lens_in_cargo_turns_mining_off_with_a_reason() -> None:
    game = Game()
    game.lasers[0]["charge"] = None
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    assert game.sent == [] and not auto.enabled["mine"]
    assert auto.messages["mine"] == "turned off: no lens or charge in cargo"


def test_empty_coolant_says_what_is_missing() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    game.beam.update(
        firing=True,
        heat={"overheated": True, "release_in_s": 30},
        coolant={"units": 0, "refills_from": "cargo"},
    )
    run(auto, game)
    assert auto.messages["mine"] == (
        "overheated and coolant is empty: no Coolant in cargo"
    )
    assert game.commands() == ["start_mining", "stop_mining"]


def test_a_damaged_hull_pauses_everything_but_the_alarm() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True, "alarm": True, "collect": True})
    run(auto, game)
    game.beam.update(firing=True, hitting=True)
    game.vitals = {"hull_hp": 1000, "hull_damage": 600}
    game.nearby = [thing(7, 25, "Silicate Regoliths", 120.0)]
    run(auto, game, steps=2)
    assert game.commands() == ["start_mining", "stop_mining"]
    assert auto.messages["collect"] == "paused: hull at 40% (minimum 50%)"
    assert auto.alarm["state"] == "clear" and auto.enabled["mine"]
    game.vitals = None
    run(auto, game)
    assert auto.messages["mine"] == "paused: hull unreadable"
    game.beam.update(firing=False)
    configure(auto, {"hull_min": 0})
    run(auto, game)
    assert "take" in game.commands()


def test_queue_refines_prints_collects_and_finishes(tmp_path: Path) -> None:
    game = Game()
    store = tmp_path / "automation.json"
    game.modules = [facility(1), facility(2, kind="processor")]
    plate: Row = {"type_id": 30, "name": "Metal", "per_run": 5, "you_have": 0}
    game.recipes = {
        1: [recipe(3, "Part", 20, 1, 0, inputs=[plate])],
        2: [recipe(4, "Metal", 30, 5, 9, "refine")],
    }
    auto = game.automation(store)
    configure(auto, {"queue_add": {"item": "Part", "quantity": 2}, "queue": True})
    run(auto, game)
    assert game.sent[-1][1] == {"module_id": 2, "recipe_id": 4, "runs": 2}
    metal = [{"type_name": "Metal", "quantity": 10}]
    game.modules[1]["job"] = {"state": "ready", "makes": metal}
    run(auto, game, seconds=60)
    assert game.sent[-1][0] == "collect_output"
    game.modules[1]["job"] = None
    plate["you_have"] = 10
    game.recipes[1][0]["runs_covered"] = 2
    run(auto, game, seconds=60)
    assert game.sent[-1][1] == {"module_id": 1, "recipe_id": 3, "runs": 2}
    made = [{"type_name": "Part", "quantity": 2}]
    game.modules[0]["job"] = {"state": "ready", "makes": made}
    run(auto, game, seconds=60)
    assert game.sent[-1][0] == "collect_output" and not auto.jobs[0]["done"]
    game.modules[0]["job"] = None
    run(auto, game, seconds=60)
    assert auto.jobs[0]["done"] and auto.jobs[0]["ordered"] == 2
    assert len(game.sent) == 4
    again = game.automation(store)
    assert again.jobs[0]["done"] and not again.enabled["queue"]


def test_queue_entries_can_be_paused_and_removed() -> None:
    game = Game()
    game.modules = [facility(1)]
    game.recipes = {1: [recipe(3, "Fuel", 20, 1, 25)]}
    auto = game.automation()
    configure(auto, {"queue_add": {"item": "Fuel", "quantity": 3}})
    run(auto, game)
    assert game.sent == []  # adding does not start the queue
    number = auto.jobs[0]["id"]
    configure(auto, {"queue_pause": {"id": number, "paused": True}, "queue": True})
    run(auto, game)
    assert game.sent == []
    configure(auto, {"queue_remove": number})
    assert auto.status()["jobs"] == []
    with pytest.raises(ValueError, match="queue entry"):
        configure(auto, {"queue_add": {"item": "Fuel", "quantity": 0}})


SHIELD = 77


def shielded_game() -> tuple[Game, Automation]:
    game = Game()
    game.lasers.append(
        {
            "module_id": SHIELD,
            "online": True,
            "active": False,
            "group_name": "Countermeasure",
            "type_name": "Displacement Shield",
        }
    )
    auto = game.automation()
    configure(auto, {"cycle": True})
    return game, auto


def test_cycle_mines_shields_for_a_pilot_and_resumes_when_quiet() -> None:
    game, auto = shielded_game()
    run(auto, game)
    assert auto.phase == "mining" and "start_mining" in game.commands()

    game.nearby = [thing(9, 6, "Modular", 5000)]
    game.sent.clear()
    run(auto, game)
    assert auto.phase == "shielded"
    assert game.commands()[:2] == ["stop_mining", "activate_module"]
    game.lasers[-1]["active"] = True
    run(auto, game, 5)
    assert "deactivate_module" not in game.commands()

    game.nearby = []
    run(auto, game, 2)  # quiet, but not for long enough
    assert "deactivate_module" not in game.commands()
    run(auto, game, 4)
    assert "deactivate_module" in game.commands()
    game.lasers[-1]["active"] = False
    game.sent.clear()
    run(auto, game, 2)
    assert auto.phase == "mining" and "start_mining" in game.commands()


def test_cycle_keeps_the_shield_until_the_ore_is_refined() -> None:
    game, auto = shielded_game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Pyroxene", 5, 100, covered=3, kind="refine")]}
    game.nearby = [thing(9, 6, "Modular", 5000)]
    run(auto, game)
    game.lasers[-1]["active"] = True
    game.nearby = []
    run(auto, game, 10)
    assert "start_job" in game.commands()
    assert "deactivate_module" not in game.commands()
    game.recipes = {1: []}
    run(auto, game, 2)
    assert "deactivate_module" in game.commands()


def test_cycle_ignores_an_npc_that_keeps_its_distance() -> None:
    game, auto = shielded_game()
    game.nearby = [thing(9, 11, "NPC Drone", 30000)]
    run(auto, game, 3)
    game.nearby = [thing(9, 11, "NPC Drone", 15000)]  # closing, but still far
    run(auto, game)
    assert auto.phase == "mining" and "activate_module" not in game.commands()
    game.nearby = [thing(9, 11, "NPC Drone", 8000)]
    run(auto, game)
    assert auto.phase == "shielded" and "activate_module" in game.commands()


def test_cycle_needs_a_shield_and_ends_when_cargo_is_full() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"cycle": True})
    run(auto, game)
    assert not auto.enabled["cycle"] and game.sent == []

    game, auto = shielded_game()
    run(auto, game)
    game.free = 20.0
    run(auto, game)
    assert not auto.enabled["cycle"] and "stop_mining" in game.commands()


class Shell(Game):
    """A game that also answers the Shell panel."""

    def __init__(self, **effect: object) -> None:
        super().__init__()
        self.points = 0
        self.effect = {"key": "feralization", "armed": False, "immune": False, **effect}

    async def read(self, calls: list[tuple[str, Row]]) -> Row:
        others = [c for c in calls if c[0] != "get_shell_status"]
        state = await super().read(others)
        if len(others) < len(calls):
            result = {"shell_points": self.points, "effects": [self.effect]}
            replies = cast(Row, state["commands"])
            replies["get_shell_status"] = {"ok": True, "result": result}
        return state


def test_care_uses_the_remedy_for_an_armed_effect_and_heals() -> None:
    game = Shell(armed=True)
    game.cargo = [
        {"type_name": "Psyche Inoculation", "quantity": 5, "item_id": 41},
        {"type_name": "Homeostatic Inoculation", "quantity": 5, "item_id": 42},
    ]
    auto = game.automation()
    configure(auto, {"care": True})
    run(auto, game)
    assert game.sent[0][:2] == ("use_item", {"item_id": 41})
    game.effect["immune"] = True
    game.points = 30
    run(auto, game)
    assert ("use_item", {"item_id": 42}) in [c[:2] for c in game.sent]


def test_care_prints_missing_consumables_unless_switched_off() -> None:
    game = Shell()
    game.modules = [facility(1)]
    game.recipes = {1: [recipe(119, "Psyche Inoculation", 7, 1, covered=9)]}
    auto = game.automation()
    configure(auto, {"care": True})
    run(auto, game)
    started = [args for command, args, *_ in game.sent if command == "start_job"]
    assert started == [{"module_id": 1, "recipe_id": 119, "runs": 5}]
    configure(auto, {"care": False})
    game.sent.clear()
    run(auto, game, 3, 40)
    assert game.sent == []


def test_collect_takes_floating_debris() -> None:
    game = Game()
    game.nearby = [thing(8, 17, "Salvage", 700.0)]
    auto = game.automation()
    configure(auto, {"collect": True})
    run(auto, game)
    assert game.sent == [("take", {"ball_id": 8}, "cargo")]


def test_mine_cuts_salvageable_wreckage() -> None:
    game = Game()
    game.contacts = [
        Contact(7, "Salvageable Wreckage", "Cuttable Container Debris", 700.0, False)
    ]
    auto = game.automation()
    configure(auto, {"mine": True})
    run(auto, game)
    assert ("start_mining", {"ball_id": 7}) in [
        (command, {"ball_id": args.get("ball_id")}) for command, args, *_ in game.sent
    ]


def test_mine_carries_on_past_a_distant_idle_npc() -> None:
    game = Game()
    game.contacts = [ROCK]
    game.nearby = [thing(9, 11, "NPC Drone", 15000)]
    auto = game.automation()
    configure(auto, {"mine": True, "alarm_radius_m": 100000})
    run(auto, game, 3)
    assert "start_mining" in game.commands()


def test_a_step_reads_together_and_each_thing_once() -> None:
    game = Shell()
    auto = game.automation()
    configure(auto, {"collect": True, "refine": True, "care": True, "mine": True})
    game.contacts = []
    run(auto, game)
    frame = game.frames[0]
    assert len(frame) == len(set(frame)) and "list_cargo" in frame
    reads = [name for names in game.frames for name in names]
    # The industry work runs beside the step and reads the cargo for itself.
    assert reads.count("list_overview") == 1 and reads.count("list_cargo") == 2


def test_an_action_discards_what_was_read_before_it() -> None:
    game = Game()
    auto = game.automation()
    configure(auto, {"mine": True, "collect": True})
    run(auto, game)  # firing the laser comes before collecting
    reads = [name for names in game.frames for name in names]
    assert game.commands() == ["start_mining"]
    assert reads.count("list_cargo") == 2


def test_a_slow_job_start_never_delays_the_alarm() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 3, "refine")]}
    auto = game.automation()
    answer = asyncio.Event()
    act = game.act

    async def slow(command: str, args: Row, scope: str) -> dict[str, object]:
        if command == "start_job":
            await answer.wait()
        return await act(command, args, scope)

    auto.ports = Ports(game.read, slow)

    async def go() -> None:
        await auto.configure({"refine": True, "alarm": True})
        game.now = 10
        await auto.step()
        game.targets = {"attacking_me": [{"name": "Raider"}], "targeted_by": []}
        for _ in range(2):  # still waiting for the game
            game.now += 10
            await auto.step()
        assert auto.alarm["state"] == "alert" and not game.sent
        answer.set()
        await auto.step()
        assert game.commands() == ["start_job"]

    asyncio.run(go())


def test_a_job_that_started_without_an_answer_is_not_a_failure() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 3, "refine")]}
    auto = game.automation()

    async def lost(command: str, args: Row, scope: str) -> dict[str, object]:
        game.sent.append((command, args, scope))
        game.modules[0]["job"] = {"state": "running", "recipe_id": 10}
        return {"ok": False, "error": "timeout (command may have been applied)"}

    auto.ports = Ports(game.read, lost)
    configure(auto, {"refine": True})
    run(auto, game, 3, 40)
    assert game.commands() == ["start_job"]
    assert auto.messages["refine"].startswith("started Metal")


def test_switching_off_during_a_slow_reading_sends_nothing() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 3, "refine")]}
    auto = game.automation()
    answer = asyncio.Event()

    async def slow(calls: list[tuple[str, Row]]) -> dict[str, object]:
        if calls[0][0] == "list_recipes":
            await answer.wait()
        return await game.read(calls)

    auto.ports = Ports(game.read, game.act, slow)

    async def go() -> None:
        await auto.configure({"refine": True})
        game.now = 10
        await auto.step()
        await auto.configure({"refine": False})
        answer.set()
        await auto.step()
        assert not game.sent

    asyncio.run(go())


def test_facilities_are_read_again_when_a_job_ends() -> None:
    game = Game()
    job: Row = {"state": "running", "seconds_left": 45.0, "makes": []}
    game.modules = [facility(1, job, "processor")]
    auto = game.automation()
    configure(auto, {"refine": True})

    def reads() -> int:
        return sum(names.count("list_industry") for names in game.frames)

    run(auto, game, 4, 10)
    assert reads() == 1
    run(auto, game, 1, 20)  # its time is up
    assert reads() == 2
    auto.job_ready()  # the game said so, sooner than expected
    job.update(state="ready", seconds_left=0.0)
    run(auto, game, 1, 2)
    assert reads() == 3 and game.commands() == ["collect_output"]


def recipe_reads(game: Game) -> int:
    return sum(names.count("list_recipes") for names in game.frames)


ORE_INPUT: Row = {"type_id": 7, "name": "Ore", "per_run": 10.0, "you_have": 0}


def ore(quantity: float) -> list[Row]:
    return [{"type_id": 7, "type_name": "Ore", "quantity": quantity}]


def test_queued_jobs_run_longer_than_the_others() -> None:
    game = Game()
    game.modules = [facility(2)]
    listed = {**recipe(20, "Part", 6, 1, 1000), "max_runs": 1000, "run_seconds": 5.0}
    game.recipes = {2: [listed]}
    auto = game.automation()
    configure(auto, {"queue_add": {"item": "Part", "quantity": 347}, "queue": True})
    run(auto, game, 1, 7)
    assert game.sent[-1][1]["runs"] == 120  # ten minutes
    game = Game()
    game.modules, game.recipes = [facility(2)], {2: [listed]}
    auto = game.automation()
    configure(auto, {"rules": [{"item": "Part", "keep": 347}], "stock": True})
    run(auto, game, 1, 7)
    assert game.sent[-1][1]["runs"] == 50


def test_recipes_are_read_once_and_then_follow_the_cargo() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor"), facility(2)]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 0, "refine", [ORE_INPUT])]}
    auto = game.automation()
    configure(auto, {"refine": True})
    run(auto, game, 5, 7)
    assert recipe_reads(game) == 1 and not game.sent  # the processor alone
    game.cargo = ore(35)
    run(auto, game, 1, 7)
    assert game.sent[-1][1] == {"module_id": 1, "recipe_id": 10, "runs": 3}
    game.cargo = ore(5)  # the job took the rest
    run(auto, game, 1, 40)
    assert len(game.sent) == 1 and recipe_reads(game) == 1
    configure(auto, {"refine_filter": "metal"})
    run(auto, game, 1, 180)
    assert recipe_reads(game) == 1
    run(auto, game, 1, 1800)  # storage in range may have changed
    assert recipe_reads(game) == 2


def test_a_finished_job_does_not_read_the_recipes_again() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 2, "refine", [ORE_INPUT])]}
    game.recipes[1][0]["inputs_per_run"] = [{**ORE_INPUT, "you_have": 20.0}]
    game.cargo = ore(20)
    auto = game.automation()
    configure(auto, {"refine": True})
    run(auto, game)
    game.modules[0]["job"] = {"state": "ready", "makes": []}
    game.cargo = ore(40)
    run(auto, game, 1, 31)
    game.modules[0]["job"] = None
    run(auto, game, 1, 31)
    assert game.commands() == ["start_job", "collect_output", "start_job"]
    assert game.sent[-1][1]["runs"] == 4
    assert recipe_reads(game) == 1


def test_a_refused_job_reads_the_recipes_again() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 0, "refine", [ORE_INPUT])]}
    auto = game.automation()
    configure(auto, {"refine": True})
    run(auto, game)
    game.cargo = ore(35)
    game.refuse = {"start_job"}
    run(auto, game)
    assert game.commands() == ["start_job"] and recipe_reads(game) == 1
    run(auto, game)
    assert recipe_reads(game) == 2 and len(game.sent) == 1  # the game says none


def test_a_job_that_keeps_being_refused_reads_the_recipes_seldom() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: [recipe(10, "Metal", 5, 100, 3, "refine")]}
    game.refuse = {"start_job"}
    auto = game.automation()
    configure(auto, {"refine": True})
    run(auto, game, 17, 10)
    assert recipe_reads(game) == 2
    run(auto, game, 6, 10)
    assert recipe_reads(game) == 3


def test_unreadable_recipes_are_not_asked_for_at_every_step() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor")]
    game.recipes = {1: cast(list[Row], None)}
    auto = game.automation()
    configure(auto, {"refine": True})
    asked: list[str] = []
    read = game.read

    async def failing(calls: list[tuple[str, Row]]) -> dict[str, object]:
        asked.extend(name for name, _ in calls)
        state = await read(calls)
        if "list_recipes" in cast(Row, state["commands"]):
            return {"available": False, "commands": {}}
        return state

    auto.ports = Ports(failing, game.act)
    run(auto, game, 5, 10)
    assert asked.count("list_recipes") == 1
    run(auto, game, 1, 20)
    assert asked.count("list_recipes") == 2


def test_recount_matches_what_the_game_would_list() -> None:
    either: Row = {
        "type_id": None,
        "qualifying_types": [{"type_id": 1}, {"type_id": 2}],
        "per_run": 10.0,
        "you_have": 60.0,
    }
    fixed: Row = {"type_id": 3, "per_run": 1.0, "you_have": 100.0}
    listed = recipe(1, "Part", 9, 1, 6, inputs=[either, fixed])
    before: dict[object, float] = {1: 60.0, 2: 30.0, 3: 40.0}  # 60 more in storage
    after = recount(listed, before, {1: 20.0, 2: 50.0, 3: 0.0})
    assert after["runs_covered"] == 5  # most of one type, never their sum
    assert [i["you_have"] for i in cast(list[Row], after["inputs_per_run"])] == [50, 60]
    assert recount(listed, before, {1: 9e9, 3: 9e9})["runs_covered"] == 25  # max_runs
    assert recount(listed, before, dict(before)) is listed


def test_a_met_stock_rule_reads_no_recipes() -> None:
    game = Game()
    game.modules = [facility(1)]
    game.cargo = [{"type_name": "Fuel", "quantity": 9}]
    auto = game.automation()
    configure(auto, {"stock": True, "rules": [{"item": "Fuel", "keep": 5}]})
    run(auto, game, 3)
    assert recipe_reads(game) == 0
    assert auto.status()["stock_status"] == {"Fuel": "ok: 9"}


def test_the_alarm_is_checked_between_slow_recipe_reads() -> None:
    game = Game()
    game.modules = [facility(1, kind="processor"), facility(2, kind="processor")]
    game.recipes = {2: [recipe(10, "Ore", 5, 100, covered=3, kind="refine")]}
    auto = game.automation()
    configure(auto, {"refine": True, "alarm": True})
    run(auto, game, 1, 2)
    assert recipe_reads(game) == 1 and not game.sent
    run(auto, game, 1, 2)
    assert recipe_reads(game) == 2 and game.commands() == ["start_job"]
    names = [name for frame in game.frames for name in frame]
    first, second = (i for i, n in enumerate(names) if n == "list_recipes")
    assert "list_targets" in names[first:second]


def test_who_aims_at_you_is_named_and_pointed_at_first() -> None:
    game = Game()
    game.nearby = [
        *INERT,
        thing(8, 6, "Modular", 1000.0),
        thing(9, 11, "Conservator Drone", 3000.0),
    ]
    auto = game.automation()
    game.targets["targeted_by"] = ["9"]  # ball ids, as the live game answers
    configure(auto, {"alarm": True})
    run(auto, game)
    aiming = [t for t in auto.alarm["threats"] if t["why"] == "targeted_by"]
    assert [t["name"] for t in aiming] == ["Conservator Drone"]
    assert list(auto.pointed().items()) == [("9", True), ("8", False)]
    configure(auto, {"alarm_lines": False})
    assert auto.pointed() == {}
    assert auto.settings()["alarm_lines"] is False


def printer_and_assembler(
    covered: int, seconds: float = 100.0
) -> tuple[Game, Automation]:
    """Two facilities with the same recipe; the assembler makes one at a time."""
    game = Game()
    game.modules = [facility(1), facility(2)]
    part = {**recipe(3, "Part", 20, 1, covered), "run_seconds": seconds}
    game.recipes = {
        1: [{**part, "max_runs": 5}, recipe(9, "Other", 90, 1, 0)],
        2: [{**part, "max_runs": 1}],
    }
    return game, game.automation()


def started(game: Game) -> list[tuple[object, object, object]]:
    return [
        (a["module_id"], a["recipe_id"], a["runs"])
        for c, a, _ in game.sent
        if c == "start_job"
    ]


def work(game: Game, module: int, name: str, type_id: int, quantity: float) -> None:
    makes = [{"type_name": name, "type_id": type_id, "quantity": quantity}]
    game.modules[module - 1]["job"] = {"state": "running", "makes": makes}


def test_queue_shares_an_item_between_free_facilities() -> None:
    game, auto = printer_and_assembler(4)
    configure(auto, {"queue_add": {"item": "Part", "quantity": 4}, "queue": True})
    run(auto, game)
    assert started(game) == [(1, 3, 2)]
    work(game, 1, "Part", 20, 2)
    run(auto, game)
    assert started(game)[1:] == [(2, 3, 1)]
    work(game, 2, "Part", 20, 1)
    run(auto, game)
    assert auto.jobs[0]["ordered"] == 3 and len(started(game)) == 2
    game.modules[1]["job"] = None  # the assembler is done first and goes on
    run(auto, game, seconds=60)
    assert started(game)[2:] == [(2, 3, 1)]
    work(game, 2, "Part", 20, 1)
    run(auto, game)
    game.modules[1]["job"] = None
    run(auto, game, seconds=60)
    assert auto.jobs[0]["ordered"] == 4 and len(started(game)) == 3


def test_stock_shares_too_and_never_makes_more_than_is_short() -> None:
    game, auto = printer_and_assembler(9)
    configure(auto, {"rules": [{"item": "Part", "keep": 2}], "stock": True})
    run(auto, game)
    first = started(game)[0]
    assert first[2] == 1
    work(game, cast(int, first[0]), "Part", 20, 1)
    run(auto, game)
    assert {m for m, _, _ in started(game)} == {1, 2}
    work(game, 1, "Part", 20, 1)
    work(game, 2, "Part", 20, 1)
    run(auto, game, 3)
    assert len(started(game)) == 2


def test_short_work_stays_in_one_facility() -> None:
    game, auto = printer_and_assembler(4, seconds=5.0)
    configure(auto, {"queue_add": {"item": "Part", "quantity": 4}, "queue": True})
    run(auto, game)
    assert started(game) == [(1, 3, 4)]


def test_a_single_run_leaves_the_more_capable_facility_free() -> None:
    game, auto = printer_and_assembler(1)
    configure(auto, {"queue_add": {"item": "Part", "quantity": 1}, "queue": True})
    run(auto, game)
    assert started(game) == [(2, 3, 1)]


def test_a_facility_that_refuses_leaves_the_work_to_the_other() -> None:
    game, auto = printer_and_assembler(4)
    configure(auto, {"queue_add": {"item": "Part", "quantity": 4}, "queue": True})
    game.refuse = {"start_job"}
    run(auto, game)
    game.refuse = set()
    run(auto, game)
    assert [m for m, _, _ in started(game)] == [1, 2]


def test_an_input_is_shared_and_only_what_is_not_coming_is_made() -> None:
    game, auto = printer_and_assembler(9)
    needed: Row = {"type_id": 20, "name": "Part", "per_run": 3, "you_have": 0}
    game.recipes[1].append(recipe(4, "Whole", 40, 1, 0, inputs=[needed]))
    configure(auto, {"queue_add": {"item": "Whole", "quantity": 1}, "queue": True})
    run(auto, game)
    assert started(game) == [(1, 3, 2)]
    work(game, 1, "Part", 20, 2)
    run(auto, game)
    assert started(game)[1:] == [(2, 3, 1)]
    game.modules.append(facility(3))
    game.recipes[3] = game.recipes[1]
    work(game, 2, "Part", 20, 1)
    run(auto, game, 2, 61)  # a third one is free, but all three are coming
    assert len(started(game)) == 2
    assert auto.jobs[0]["status"] == "waiting for a running job"


def finished(module_id: int = 1) -> Row:
    return facility(module_id, {"state": "ready", "makes": []})


def test_finished_jobs_are_collected_with_every_switch_off() -> None:
    game = Game()
    game.modules = [finished(1), finished(2)]
    auto = game.automation()
    run(auto, game, 2)
    assert [a["module_id"] for _, a, _ in game.sent] == [1, 2]
    assert game.commands() == ["collect_output"] * 2


def test_a_full_cargo_or_a_damaged_hull_does_not_hold_a_collection() -> None:
    for change in ("cargo", "hull"):
        game = Game()
        game.modules = [finished()]
        if change == "cargo":
            game.free = 10
        else:
            game.vitals = {"hull_hp": 1000, "hull_damage": 900}
        auto = game.automation()
        configure(auto, {"queue": True, "stock": True})
        run(auto, game)
        assert game.commands() == ["collect_output"], change


def test_a_refused_collection_is_tried_again_later() -> None:
    game = Game()
    game.modules = [finished()]
    game.refuse = {"collect_output"}
    auto = game.automation()
    run(auto, game, 5)
    assert len(game.sent) == 1 and "refused" in auto.messages["deliver"]
    game.refuse = set()
    run(auto, game, 3)
    assert len(game.sent) == 2


def test_idle_facilities_are_seldom_looked_at() -> None:
    game = Game()
    game.modules = [facility(1)]
    auto = game.automation()
    run(auto, game, 60, 2)  # two minutes with nothing on
    asked = [name for names in game.frames for name in names]
    assert set(asked) == {"list_industry"} and len(asked) <= 3


def test_several_items_are_queued_together_or_not_at_all() -> None:
    game = Game()
    auto = game.automation()
    configure(
        auto,
        {"queue_add": [{"item": n, "quantity": 2} for n in ("A", "B")], "queue": True},
    )
    assert [(j["id"], j["item"]) for j in auto.jobs] == [(1, "A"), (2, "B")]
    with pytest.raises(ValueError, match="queue entry"):
        configure(auto, {"queue_add": [{"item": "C", "quantity": 1}, {"item": "D"}]})
    assert len(auto.jobs) == 2


def tank(fuel: float, *cargo: tuple[int, str, float]) -> Game:
    game = Game()
    game.vitals = {
        "hull_hp": 1000,
        "hull_damage": 900,  # a damaged hull does not hold it
        "fuel": fuel,
        "fuel_capacity": 1000,
    }
    game.cargo = [
        {"type_id": t, "type_name": n, "quantity": q, "is_fuel": True}
        for t, n, q in cargo
    ]
    return game


def refuels(game: Game) -> list[object]:
    return [
        a["type_id"] for c, a, scope in game.sent if (c, scope) == ("refuel", "ship")
    ]


def test_a_low_tank_is_filled_and_a_good_one_costs_little() -> None:
    game = tank(600, (1, "D-Fuel", 50), (2, "Other Fuel", 900))
    auto = game.automation()
    configure(auto, {"refuel": True})
    run(auto, game, 60, 2)
    assert not game.sent and auto.fuel == 60
    asked = [name for names in game.frames for name in names]
    assert asked.count("get_vitals") <= 3 and "list_cargo" not in asked
    cast(Row, game.vitals)["fuel"] = 490
    run(auto, game, 1, 61)
    assert refuels(game) == [2]  # what there is most of
    cast(Row, game.vitals)["fuel"] = 1000
    run(auto, game, 2, 61)
    assert refuels(game) == [2] and auto.messages["refuel"] == "tank at 100%"


def test_only_the_chosen_fuel_is_used() -> None:
    game = tank(100, (2, "Other Fuel", 900))
    auto = game.automation()
    configure(auto, {"refuel": True, "refuel_filter": "d-fuel"})
    run(auto, game, 3, 61)
    assert not game.sent and "no fuel in cargo" in auto.messages["refuel"]
    game.cargo += [{"type_id": 1, "type_name": "D-Fuel", "quantity": 5, "is_fuel": 1}]
    run(auto, game, 1, 61)
    assert refuels(game) == [1]


@pytest.mark.parametrize("refused", [True, False])
def test_a_fuel_that_does_not_go_in_is_not_hammered(refused: bool) -> None:
    game = tank(100, (1, "D-Fuel", 50), (2, "Other Fuel", 900))
    game.refuse = {"refuel"} if refused else set()
    auto = game.automation()
    configure(auto, {"refuel": True})
    run(auto, game, 9, 61)  # the level never rises
    assert refuels(game) == [2, 1]


def test_refuel_stays_on_after_a_restart(tmp_path: Path) -> None:
    game = Game()
    store = tmp_path / "automation.json"
    configure(game.automation(store), {"refuel": True, "refuel_min": 70})
    again = game.automation(store)
    assert again.enabled["refuel"] and again.refuel_min == 70
    assert not Game().automation().enabled["refuel"]


def test_a_restart_does_not_make_an_entry_twice(tmp_path: Path) -> None:
    game, _ = printer_and_assembler(4)
    store = tmp_path / "automation.json"
    auto = game.automation(store)
    configure(auto, {"queue_add": {"item": "Part", "quantity": 1}, "queue": True})
    run(auto, game)
    work(game, cast(int, started(game)[0][0]), "Part", 20, 1)
    again = game.automation(store)
    configure(again, {"queue": True})
    run(again, game, 3)
    assert len(started(game)) == 1 and again.jobs[0]["ordered"] == 1


SRU = 31


def damaged(damage: float) -> tuple[Game, Automation]:
    game = Game()
    game.vitals = {"hull_hp": 1000, "hull_damage": damage}
    game.lasers += [
        {
            "module_id": SRU,
            "online": True,
            "active": False,
            "group_name": "Repairer",
            "type_name": "Section Repair Unit (SRU)",
        }
    ]
    auto = game.automation()
    configure(auto, {"repair": True, "repair_min": 70})
    return game, auto


def hull(game: Game, damage: float, active: bool) -> None:
    cast(Row, game.vitals)["hull_damage"] = damage
    game.lasers[-1]["active"] = active


ON = ("activate_module", {"module_id": SRU}, "ship")
OFF = ("deactivate_module", {"module_id": SRU}, "ship")


def test_the_repair_unit_runs_from_the_level_until_the_hull_is_whole() -> None:
    game, auto = damaged(300)  # exactly at the level
    run(auto, game, 30, 2)
    assert not game.sent
    asked = [name for names in game.frames for name in names]
    assert asked.count("list_modules") == 1 and asked.count("get_vitals") <= 7
    hull(game, 310, False)
    run(auto, game, 1, 31)
    assert game.sent == [ON]
    hull(game, 100, True)  # above the level, but not whole
    run(auto, game, 2, 31)
    assert game.sent == [ON]
    hull(game, 100, False)  # a unit that stops by itself is started again
    run(auto, game, 1, 31)
    assert game.sent == [ON, ON]
    hull(game, 0, True)
    run(auto, game, 1, 31)
    assert game.sent == [ON, ON, OFF]
    hull(game, 0, False)
    run(auto, game, 5, 31)
    assert len(game.sent) == 3 and auto.messages["repair"] == "hull at 100%"


def test_a_unit_left_running_is_stopped_after_a_restart() -> None:
    game, auto = damaged(0)
    hull(game, 0, True)
    run(auto, game, 1, 31)
    assert game.sent == [OFF]


def test_a_unit_that_repairs_nothing_is_not_left_running() -> None:
    game, auto = damaged(500)
    run(auto, game, 1, 31)
    hull(game, 500, True)
    run(auto, game, 10, 31)
    assert game.sent == [ON, OFF]
    hull(game, 500, False)
    run(auto, game, 10, 31)
    assert game.sent == [ON, OFF]
    assert "not rising" in auto.messages["repair"]
    run(auto, game, 10, 31)
    assert game.sent == [ON, OFF, ON]


def test_nothing_is_sent_without_a_reading_or_a_unit() -> None:
    game, auto = damaged(500)
    game.vitals = None
    run(auto, game, 2, 31)
    assert not game.sent and auto.messages["repair"] == "hull unreadable"
    game.vitals = {"hull_hp": 1000, "hull_damage": 500}
    game.lasers[-1]["online"] = False
    run(auto, game, 2, 31)
    assert not game.sent and "no repair unit" in auto.messages["repair"]


def test_the_repair_waits_behind_the_shield_and_leaves_it_up() -> None:
    game, auto = damaged(500)
    shield: Row = {
        "module_id": 9,
        "online": True,
        "active": True,
        "group_name": "Countermeasure",
        "type_name": "Displacement Shield",
    }
    game.lasers.insert(0, shield)
    run(auto, game, 5, 31)
    assert not game.sent and "waiting for the shield" in auto.messages["repair"]
    shield["active"] = False
    run(auto, game, 1, 31)
    assert game.sent == [ON]


def test_a_refused_start_is_told_and_tried_again() -> None:
    game, auto = damaged(500)
    game.refuse = {"activate_module"}
    run(auto, game, 1, 31)
    assert "could not start" in auto.messages["repair"] and auto.enabled["repair"]
    game.refuse = set()
    run(auto, game, 1, 31)
    assert game.sent == [ON, ON]


def test_repair_stays_on_after_a_restart(tmp_path: Path) -> None:
    store = tmp_path / "automation.json"
    configure(Game().automation(store), {"repair": True, "repair_min": 80})
    again = Game().automation(store)
    assert again.enabled["repair"] and again.repair_min == 80
    assert not Game().automation().enabled["repair"]
