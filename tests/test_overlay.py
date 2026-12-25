from __future__ import annotations

from pathlib import Path

from quartermaster.overlay import Option, command, parse_title, shown


def title(height: int, alpha: int, flags: int | None = None) -> str:
    bits = format(height * 128 + alpha, "018b")
    if flags is not None:
        bits = format(flags, "02b") + bits
    return "Quartermaster overlay\u2063" + bits.replace("0", "\u200b").replace(
        "1", "\u200c"
    )


def test_only_the_overlay_window_title_matches() -> None:
    assert parse_title(title(500, 92)) == (500, 92, False, False)
    assert parse_title(title(2000, 10)) == (1200, 40, False, False)
    assert parse_title(title(500, 92) + " - Google Chrome") is None
    assert parse_title("Quartermaster overlay") is None
    assert parse_title("Scan · Quartermaster") is None


def test_title_carries_the_options() -> None:
    assert parse_title(title(500, 92, 0)) == (500, 92, False, False)
    assert parse_title(title(500, 92, 1)) == (500, 92, True, False)
    assert parse_title(title(500, 92, 2)) == (500, 92, False, True)
    assert parse_title(title(46, 40, 3)) == (60, 40, True, True)


def test_override_and_hotkey_hold_until_the_checkbox_changes() -> None:
    option = Option(False)
    assert not option.follow(True)  # the command line wins over a saved box
    assert not option.follow(True)
    assert not option.follow(False)
    assert option.follow(True)
    option.flip()
    assert not option.follow(True)
    assert Option().follow(True)


def test_game_only_shows_over_the_game_or_itself() -> None:
    assert shown(False, "notepad.exe", False)
    assert shown(True, "ExeFile.exe", False)
    assert shown(True, "msedge.exe", True)
    assert not shown(True, "msedge.exe", False)
    assert not shown(True, None, False)


def test_window_uses_its_own_profile(tmp_path: Path) -> None:
    args = command(Path("edge.exe"), "http://127.0.0.1:8741/", tmp_path)
    assert "--app=http://127.0.0.1:8741/#overlay" in args
    assert f"--user-data-dir={tmp_path}" in args
