from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import cast

from quartermaster.gateway import Gateway
from quartermaster.protocol import Row
from quartermaster.sites import Sites, asteroids, belts, current_site

# Shapes as the live map and overview answered them.
CELESTIALS: list[Row] = [
    {"item_id": 500414120, "kind": "asteroid_belt", "name": ""},
    {"item_id": 700331298, "kind": "asteroid_belt_cluster", "name": "OUTER"},
    {"item_id": 901325194, "kind": "site", "name": "Abandoned Foundry"},
    {"item_id": 901325200, "kind": "site", "name": "Abandoned Foundry"},
]
OBJECTS: list[Row] = [
    {"ball_id": "1", "item_id": 901325194, "distance": 36427.0},
    {"ball_id": "2", "group_name": "Asteroid", "type_name": "Spar"},
    {"ball_id": "2", "group_name": "Asteroid", "type_name": "Spar"},
    {"ball_id": "3", "group_name": "Asteroid", "type_name": "Grist"},
    {"ball_id": "4", "group_name": "Silicate Regoliths", "type_name": "Pyroxenite"},
]


def test_groups_sites_and_finds_the_one_around_the_ship() -> None:
    groups = belts(CELESTIALS)
    assert [g["name"] for g in groups] == ["OUTER"]
    assert current_site(groups, OBJECTS) == "901325194"
    assert current_site(groups, OBJECTS[1:]) is None
    # The same rock listed by both readings counts once; chunks are not asteroids.
    assert asteroids(OBJECTS) == {"Spar": 1, "Grist": 1}


def test_remembers_the_most_seen_of_each_type(tmp_path: Path) -> None:
    store = tmp_path / "sites.json"
    sites = Sites(cast(Gateway, None), store)
    sites.remember("9", Counter({"Spar": 2, "Grist": 1}))
    sites.remember("9", Counter({"Spar": 1}))
    sites.remember("9", Counter())
    again = Sites(cast(Gateway, None), store)
    assert again.seen["9"]["asteroids"] == {"Grist": 1, "Spar": 2}
