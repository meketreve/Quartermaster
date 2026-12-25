"""The Windows side against a real pipe, with this process as the game."""

# pyright: basic, reportAttributeAccessIssue=false, reportArgumentType=false

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

import pywintypes
import win32file
import win32pipe

from quartermaster import windows
from quartermaster.errors import Failure
from quartermaster.windows import Client, Pipe, WindowsGame, registered

PID = os.getpid()
NAME = rf"\\.\pipe\frontier_client_api_{PID}_0123abcd"


def client(**changes: object) -> Client:
    fields = {
        "character": "Fixture",
        "character_id": "1",
        "instance": "x",
        "install": "C:\\Game",
        "pid": PID,
        "pipe": NAME,
    }
    return Client(**{**fields, **changes})


def server(replies: list[bytes | None]) -> threading.Thread:
    """Answer each message with the next reply; None leaves it unanswered."""
    pipe = win32pipe.CreateNamedPipe(
        NAME,
        win32pipe.PIPE_ACCESS_DUPLEX,
        win32pipe.PIPE_TYPE_MESSAGE | win32pipe.PIPE_READMODE_MESSAGE,
        1,
        1 << 20,
        1 << 20,
        0,
        None,
    )

    def work() -> None:
        try:
            win32pipe.ConnectNamedPipe(pipe, None)
            for reply in replies:
                win32file.ReadFile(pipe, 1 << 20)
                if reply is not None:
                    win32file.WriteFile(pipe, reply)
            win32file.ReadFile(pipe, 1)  # until the other end closes
        except pywintypes.error:
            pass
        finally:
            pipe.Close()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


@pytest.fixture
def trusted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows, "_image", lambda _: "C:\\Game\\bin64\\exefile.exe")


@pytest.mark.usefixtures("trusted")
@pytest.mark.parametrize("size", [5, windows.CHUNK, windows.CHUNK + 1, 900_000])
def test_messages_of_any_size_arrive_whole(size: int) -> None:
    reply = os.urandom(size)
    thread = server([reply, b"second"])

    async def go() -> None:
        pipe = await WindowsGame().open(client())
        for expected in (reply, b"second"):
            await pipe.send(b"question")
            async with asyncio.timeout(5):
                assert await pipe.receive() == expected
        pipe.close()

    asyncio.run(go())
    thread.join(5)
    assert not thread.is_alive()


@pytest.mark.usefixtures("trusted")
def test_giving_up_on_a_reply_is_clean() -> None:
    thread = server([None])

    async def go() -> None:
        pipe: Pipe = await WindowsGame().open(client())
        await pipe.send(b"question")
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.1):
                await pipe.receive()
        pipe.close()

    asyncio.run(go())
    thread.join(5)
    assert not thread.is_alive()


def test_only_the_game_itself_is_trusted() -> None:
    server([])
    with pytest.raises(Failure, match="Nothing was sent"):
        asyncio.run(WindowsGame().open(client()))  # this is Python, not the game


def test_no_game_on_the_other_end() -> None:
    with pytest.raises(Failure, match="does not answer"):
        asyncio.run(WindowsGame().open(client()))


def registration(folder: Path, **changes: object) -> Path:
    row = {
        "heartbeat": time.time(),
        "started_at": time.time() - 60,
        "pid": PID,
        "pipe_name": NAME,
        "character_name": "Fixture",
        "character_id": 1,
        "instance_id": "x",
        "root": "C:\\Game",
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"client-{len(list(folder.iterdir()))}.json"
    path.write_text(json.dumps({**row, **changes}))
    return path


def test_finds_the_one_game_that_is_open(tmp_path: Path) -> None:
    folder = tmp_path / "frontier-client-api" / "registry"
    find = WindowsGame().find
    with pytest.raises(Failure, match="not open"):
        asyncio.run(find())
    registration(folder, heartbeat=time.time() - 60)
    registration(folder)
    (folder / "half.json").write_text('{"heart')
    found = asyncio.run(find())
    assert (found.character, found.character_id, found.pipe) == ("Fixture", "1", NAME)
    registration(folder)
    with pytest.raises(Failure, match="More than one"):
        asyncio.run(find())


@pytest.mark.parametrize(
    "changes",
    [
        {"pipe_name": r"\\elsewhere\pipe\frontier_client_api_1_00"},
        {"pid": PID + 1},
        {"character_name": None},
    ],
)
def test_a_wrong_registration_is_not_followed(
    tmp_path: Path, changes: dict[str, object]
) -> None:
    with pytest.raises(Failure):
        registered(registration(tmp_path / "r", **changes), time.time())
