"""Always-on-top browser window over the game.

A separate window, never injected into the game process. It shows above
Frontier when the game runs windowed or borderless.

The page asks for height, opacity and options through zero-width bits in its
title. Ctrl+Alt+O switches click-through, since a click-through window cannot
be clicked.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

from .errors import SetupFailure

# Set by the overlay page; a normal browser tab carries a suffix and never matches.
# 18 bits of height and opacity, optionally led by 2 option bits.
TITLE = re.compile(
    "Quartermaster overlay\u2063((?:[\u200b\u200c]{2})?[\u200b\u200c]{18})"
)
BROWSERS = (
    r"Microsoft\Edge\Application\msedge.exe",
    r"Google\Chrome\Application\chrome.exe",
)
OPEN_TIMEOUT_S = 20.0
GAME_PROCESS = "exefile.exe"
HOTKEY_NAME = "Ctrl+Alt+O"


class Wanted(NamedTuple):
    height: int  # CSS pixels
    alpha: int  # opacity percent
    through: bool = False  # clicks pass to the window underneath
    game_only: bool = False  # shown only over the game or itself


def parse_title(title: str) -> Wanted | None:
    """What the overlay page asks of its window, if the title is ours."""
    found = TITLE.fullmatch(title)
    if not found:
        return None
    bits = found[1].replace("\u200b", "0").replace("\u200c", "1")
    flags, value = divmod(int(bits, 2), 1 << 18)
    height, alpha = divmod(value, 128)
    return Wanted(
        min(max(height, 60), 1200),
        min(max(alpha, 40), 100),
        bool(flags & 1),
        bool(flags & 2),
    )


class Option:
    """A switch set by the page, overridden by the command line or the hotkey.

    The override lasts until the pilot changes the page's own checkbox.
    """

    def __init__(self, override: bool | None = None) -> None:
        self.value = bool(override)
        self._override = override
        self._page: bool | None = None

    def follow(self, page: bool) -> bool:
        if self._page is None:
            self.value = page if self._override is None else self._override
        elif page != self._page:
            self.value = page
        self._page = page
        return self.value

    def flip(self) -> None:
        self.value = not self.value


def shown(game_only: bool, process: str | None, own: bool) -> bool:
    """Whether the overlay shows, given who owns the foreground window."""
    return not game_only or own or (process or "").lower() == GAME_PROCESS


def process_name(pid: int) -> str | None:
    """Executable file name of a Windows process, if it can be queried."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)  # query limited information
    if not handle:
        return None
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(
            wintypes.HANDLE(handle), 0, path, ctypes.byref(size)
        ):
            return None
        return path.value.rsplit("\\", 1)[-1]
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def find_browser() -> Path:
    for variable in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        root = os.environ.get(variable)
        for relative in BROWSERS:
            if root and (candidate := Path(root) / relative).is_file():
                return candidate
    raise SetupFailure("no_browser", "The overlay needs Microsoft Edge or Chrome.")


def command(browser: Path, url: str, profile: Path) -> list[str]:
    return [
        str(browser),
        f"--app={url.rstrip('/')}/#overlay",
        f"--user-data-dir={profile}",
        "--window-size=400,500",
        "--window-position=40,120",
        "--no-first-run",
        "--no-default-browser-check",
    ]


def run(
    url: str,
    profile: Path,
    click_through: bool | None = None,
    game_only: bool | None = None,
) -> None:
    """Open the window and keep it on top until the pilot closes it.

    None leaves an option to the page's checkbox.
    """
    if sys.platform != "win32":
        raise SetupFailure("unsupported", "The overlay is available on Windows only.")
    import ctypes

    import pywintypes
    import win32api
    import win32con
    import win32gui
    import win32process

    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    def windows() -> list[tuple[int, Wanted]]:
        found: list[tuple[int, Wanted]] = []

        def visit(handle: int, _: object) -> bool:
            wanted = parse_title(win32gui.GetWindowText(handle))
            if wanted and win32gui.IsWindowVisible(handle):
                found.append((handle, wanted))
            return True

        win32gui.EnumWindows(visit, None)
        return found

    def foreground(ours: list[int]) -> tuple[str | None, bool]:
        """Process name of the foreground window and whether it is the overlay."""
        handle = win32gui.GetForegroundWindow()
        if not handle:
            return None, False
        pid = win32process.GetWindowThreadProcessId(handle)[1]
        # Popups such as menus are other windows of the overlay's own process.
        own = pid in {win32process.GetWindowThreadProcessId(h)[1] for h in ours}
        return process_name(pid), own

    def style(handle: int, through: bool, alpha: int) -> None:
        current = win32api.GetWindowLong(handle, win32con.GWL_EXSTYLE)
        current = (current & ~win32con.WS_EX_TRANSPARENT) | win32con.WS_EX_LAYERED
        if through:
            current |= win32con.WS_EX_TRANSPARENT
        win32api.SetWindowLong(handle, win32con.GWL_EXSTYLE, current)
        win32gui.SetLayeredWindowAttributes(  # pyright: ignore[reportUnknownMemberType]
            handle, 0, alpha * 255 // 100, win32con.LWA_ALPHA
        )

    if not windows():
        subprocess.Popen(command(find_browser(), url, profile))
    # A thread hotkey: its messages arrive in this loop's queue.
    hotkey = True
    try:
        win32gui.RegisterHotKey(
            None,
            1,
            win32con.MOD_CONTROL | win32con.MOD_ALT | 0x4000,  # no repeat
            ord("O"),
        )
    except pywintypes.error:
        hotkey = False
        print(
            f"{HOTKEY_NAME} is taken by another program. Click-through stays off.",
            file=sys.stderr,
        )
    through = Option(click_through)
    only_game = Option(game_only)
    deadline = time.monotonic() + OPEN_TIMEOUT_S
    applied: dict[int, tuple[int, int, bool]] = {}
    seen = False
    try:
        while True:
            open_now = windows()
            if open_now:
                seen = True
            elif seen:
                return
            elif time.monotonic() > deadline:
                raise SetupFailure("overlay_failed", "The overlay window did not open.")
            for _, wanted in open_now[:1]:
                through.follow(wanted.through)
                only_game.follow(wanted.game_only)
            while (
                hotkey
                and win32gui.PeekMessage(  # pyright: ignore[reportUnknownMemberType]
                    0, win32con.WM_HOTKEY, win32con.WM_HOTKEY, win32con.PM_REMOVE
                )[0]
            ):
                through.flip()
            for handle, wanted in open_now:
                try:
                    process, own = foreground([h for h, _ in open_now])
                    # Faded out instead of hidden, so it is still found above.
                    visible = shown(only_game.value, process, own)
                    alpha = wanted.alpha if visible else 0
                    passes = not visible or (through.value and hotkey)
                    last = applied.get(handle)
                    if last is None or last[1:] != (alpha, passes):
                        style(handle, passes, alpha)
                    flags = win32con.SWP_NOMOVE | win32con.SWP_NOACTIVATE
                    width = 0
                    tall = 0
                    # Resize only when the page asks, so a manual resize is kept.
                    if last is None or last[0] != wanted.height:
                        left, _, right, _ = win32gui.GetWindowRect(handle)
                        scale = ctypes.windll.user32.GetDpiForWindow(handle) / 96
                        width, tall = right - left, round(wanted.height * scale)
                    else:
                        flags |= win32con.SWP_NOSIZE
                    win32gui.SetWindowPos(
                        handle, win32con.HWND_TOPMOST, 0, 0, width, tall, flags
                    )
                    applied[handle] = (wanted.height, alpha, passes)
                except pywintypes.error:
                    continue  # closed between listing and styling
            time.sleep(0.25)
    finally:
        # Never leave behind a window that is invisible or cannot be clicked.
        for handle, wanted in windows():
            try:
                style(handle, False, wanted.alpha)
            except pywintypes.error:
                continue
        if hotkey:
            win32gui.UnregisterHotKey(None, 1)
