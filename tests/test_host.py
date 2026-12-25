import asyncio
import json
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer, unused_port
from fake_game import FakeGame, FakeVault

from quartermaster import host
from quartermaster.around import surroundings
from quartermaster.errors import SetupFailure
from quartermaster.gateway import Gateway
from quartermaster.transfer import bring


def test_answers_this_computer_only_and_stops_with_the_token() -> None:
    async def go() -> None:
        stop = asyncio.Event()
        port = unused_port()
        app = host.build(Gateway(FakeGame(), FakeVault()), port, "secret", stop)
        async with TestClient(TestServer(app, port=port)) as client:
            reply = await client.get("/api/status")
            assert (await reply.json())["pid"]
            elsewhere = {"Host": "example.com"}
            for path in ("/", "/api/status", "/api/automation", "/api/around"):
                assert (await client.get(path, headers=elsewhere)).status == 403
            around = await (await client.get("/api/around")).json()
            assert around == {"read": True, "system": None, "contacts": []}
            # Changes need a header that another page cannot send.
            assert (await client.post("/api/automation", json={})).status == 403
            for given in ("", "wrong"):
                headers = {"X-Quartermaster-Token": given}
                assert (await client.post("/api/stop", headers=headers)).status == 403
            assert not stop.is_set()
            headers = {"X-Quartermaster-Token": "secret"}
            assert (await client.post("/api/stop", headers=headers)).status == 200
            assert stop.is_set()

    asyncio.run(go())


def test_starts_with_every_switch_off() -> None:
    async def go() -> None:
        stop = asyncio.Event()
        port = unused_port()
        app = host.build(Gateway(FakeGame(), FakeVault()), port, "secret", stop)
        async with TestClient(TestServer(app, port=port)) as client:
            enabled = (await (await client.get("/api/automation")).json())["enabled"]
            # This one only holds mining back, and does nothing by itself.
            assert [k for k, on in enabled.items() if on] == ["stop_on_alarm"]

    asyncio.run(go())


def test_one_host_per_profile_and_never_beside_shipmind(tmp_path: Path) -> None:
    home = host.profile()
    assert home == tmp_path / ".quartermaster" and not host.held(home)
    assert host.status() == {"state": "stopped"} == host.stop()
    with host.owned(home):
        assert host.held(home)
        with pytest.raises(SetupFailure, match="already running"):
            host.start(0)
    with host.owned(tmp_path / ".shipmind"), pytest.raises(SetupFailure) as error:
        host.start(0)
    assert error.value.reason == "shipmind"


def test_starts_and_stops_in_the_background() -> None:
    port = unused_port()
    report = host.start(port)
    try:
        assert report["url"] == f"http://127.0.0.1:{port}/"
        assert host.status()["state"] == "running"
    finally:
        assert host.stop() == {"state": "stopped"}
    assert not (host.profile() / "host.json").exists()


def test_imports_from_shipmind_with_the_switches_off(tmp_path: Path) -> None:
    home, old = tmp_path / "new", tmp_path / ".shipmind"
    with pytest.raises(SetupFailure):
        bring(home)
    old.mkdir()
    saved = {"refuel": True, "repair": True, "care": True, "refuel_min": 90}
    (old / "automation.json").write_text(json.dumps(saved))
    (old / "notes.json").write_text('{"1": {}}')
    assert bring(home)["copied"] == ["notes.json", "automation.json"]
    now = json.loads((home / "automation.json").read_text())
    off = {"refuel": False, "repair": False, "care": False}
    assert now == {**off, "refuel_min": 90}
    assert json.loads((old / "automation.json").read_text()) == saved
    (home / "notes.json").write_text("mine")
    assert bring(home)["copied"] == []
    assert (home / "notes.json").read_text() == "mine"


def test_reads_the_surroundings() -> None:
    contact = {"type_id": 5, "type_name": "Spar", "group_name": "Asteroid"}
    state = {
        "commands": {
            "list_overview": {"ok": True, "result": {"objects": [contact, None]}},
            "get_map_info": {"ok": True, "result": {"title": "E6T-7Q8"}},
        }
    }
    found = surroundings(state)
    assert found["system"] == "E6T-7Q8"
    assert found["contacts"][0]["group"] == "Asteroid"
    assert not surroundings({"commands": {}})["read"]
