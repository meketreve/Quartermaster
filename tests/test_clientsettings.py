from __future__ import annotations

import struct
from pathlib import Path

import pytest

from quartermaster.clientsettings import list_settings, resolve, set_int
from quartermaster.errors import SetupFailure

FILETIME = 133_000_000_000_000_000


def entry(value: bytes, name: str) -> bytes:
    size = len(name)
    length = bytes([size]) if size < 128 else bytes([0x80 | size & 0x7F, size >> 7])
    return (
        b"\x2c\x2f\x08"
        + struct.pack("<Q", FILETIME)
        + value
        + b"\x12"
        + length
        + name.encode()
    )


DATA = (
    b"\x7e\x05\x00\x00\x00\x16\x03"
    + entry(b"\x06\x02", "input_scheme")
    + entry(b"\x1f", "allow_programs")
    + entry(b"\x12\x02ok", "n" * 130)
)


@pytest.fixture
def profile(tmp_path: Path) -> Path:
    path = tmp_path / "core_user_1.dat"
    path.write_bytes(DATA)
    return path


def closed() -> bool:
    return False


def test_lists_saved_settings(profile: Path) -> None:
    listed = list_settings(profile)
    assert [(s["name"], s["value"]) for s in listed] == [
        ("input_scheme", "2"),
        ("allow_programs", "true"),
        ("n" * 130, "'ok'"),
    ]
    assert listed[0]["saved_at"]
    assert [s["name"] for s in list_settings(profile, "ALLOW")] == ["allow_programs"]


def test_set_changes_one_byte_after_a_backup(profile: Path) -> None:
    result = set_int(profile, "input_scheme", 1, running=closed)
    assert (result["old"], result["new"], result["written"]) == (2, 1, True)
    assert Path(result["backup"]).read_bytes() == DATA
    written = profile.read_bytes()
    assert len(written) == len(DATA)
    assert [(a, b) for a, b in zip(DATA, written) if a != b] == [(2, 1)]
    assert len(list(profile.parent.iterdir())) == 2


def test_dry_run_writes_nothing(profile: Path) -> None:
    result = set_int(profile, "input_scheme", 1, dry_run=True, running=lambda: True)
    assert result["written"] is False
    assert profile.read_bytes() == DATA
    assert list(profile.parent.iterdir()) == [profile]


@pytest.mark.parametrize(
    ("name", "value", "running", "reason"),
    [
        ("input_scheme", 1, True, "game_running"),
        ("input_scheme", 256, False, "bad_value"),
        ("allow_programs", 1, False, "not_an_integer"),
        ("missing", 1, False, "unknown_setting"),
    ],
)
def test_refusals_leave_the_file_alone(
    profile: Path, name: str, value: int, running: bool, reason: str
) -> None:
    with pytest.raises(SetupFailure) as failure:
        set_int(profile, name, value, running=lambda: running)
    assert failure.value.reason == reason
    assert profile.read_bytes() == DATA
    assert list(profile.parent.iterdir()) == [profile]


def test_resolves_a_name_in_the_client_folders(tmp_path: Path) -> None:
    folder = tmp_path / "x_eve_frontier_stillness" / "settings_Default"
    folder.mkdir(parents=True)
    (folder / "core_user_9.dat").write_bytes(DATA)
    assert resolve("core_user_9.dat", tmp_path) == folder / "core_user_9.dat"
    with pytest.raises(SetupFailure, match="core_user_9.dat"):
        resolve("core_user_8.dat", tmp_path)
