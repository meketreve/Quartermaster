"""Find the running game on Windows, talk to its pipe and keep the grant."""

# pywin32 has no usable types.
# pyright: basic, reportAttributeAccessIssue=false

import asyncio
import ctypes
import hashlib
import json
import ntpath
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pywintypes
import win32api
import win32con
import win32cred
import win32event
import win32file
import win32pipe
import win32security
import winerror

from .access import Grant
from .errors import Failure
from .protocol import Player, Row, decode

ALIVE_S = 30.0  # the game renews its registration more often than this
CHUNK = 64 * 1024
MAX_REPLY = 16 * 1024 * 1024
GAME = ntpath.join("bin64", "exefile.exe")
NO_PIPE = "The game does not answer. Allow external programs in its settings."


@dataclass(frozen=True)
class Client(Player):
    pid: int = 0
    pipe: str = ""
    started: float = 0.0


def registered(path: Path, now: float) -> Client | None:
    """One game window as it registered itself. None when it has ended."""
    row = decode(path.read_bytes())
    beat, pid, pipe = row.get("heartbeat"), row.get("pid"), row.get("pipe_name")
    if not isinstance(beat, (int, float)) or now - beat >= ALIVE_S:
        return None
    if (
        not isinstance(pid, int)
        or not isinstance(pipe, str)
        # Only ever open the pipe this process would have made.
        or not re.fullmatch(rf"\\\\\.\\pipe\\frontier_client_api_{pid}_\w+", pipe)
    ):
        raise Failure("The game's registration is not valid.")
    name, ident = row.get("character_name"), row.get("character_id")
    if not isinstance(name, str) or not name or not isinstance(ident, int):
        raise Failure("Enter the game with a character first.")
    return Client(
        character=name,
        character_id=str(ident),
        instance=str(row.get("instance_id")),
        install=ntpath.normpath(str(row.get("root"))),
        pid=pid,
        pipe=pipe,
        started=float(row.get("started_at") or 0),
    )


def _user(process: Any) -> Any:
    token = win32security.OpenProcessToken(process, win32con.TOKEN_QUERY)
    try:
        return win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    finally:
        token.Close()


def _image(process: Any) -> str:
    text = ctypes.create_unicode_buffer(32768)
    size = ctypes.c_ulong(len(text))
    done = ctypes.windll.kernel32.QueryFullProcessImageNameW(
        ctypes.c_void_p(int(process)), 0, text, ctypes.byref(size)
    )
    return text.value if done else ""


def check_server(handle: Any, client: Client) -> None:
    """The token goes through this pipe: be sure the game is on the other end."""
    if win32pipe.GetNamedPipeServerProcessId(handle) == client.pid:
        process = win32api.OpenProcess(
            win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, client.pid
        )
        try:
            same_user = _user(process) == _user(win32api.GetCurrentProcess())
            image = ntpath.normcase(_image(process))
            if same_user and image == ntpath.normcase(
                ntpath.join(client.install, GAME)
            ):
                return
        finally:
            process.Close()
    raise Failure("The pipe does not belong to the game. Nothing was sent.")


class Pipe:
    """Messages over an overlapped pipe handle in message mode."""

    def __init__(self, handle: Any) -> None:
        self._handle = handle

    async def _finished(self, operation: Any) -> int:
        """Bytes moved once the operation ends. Cancelling also stops it."""
        proactor: Any = getattr(asyncio.get_running_loop(), "_proactor", None)
        if proactor is None:
            raise Failure("This event loop cannot wait for Windows pipes.")
        # Waiting on the event wakes at once; polling costs a 15 ms timer tick.
        waiting = proactor.wait_for_handle(int(operation.hEvent))
        try:
            await asyncio.shield(waiting)
        except asyncio.CancelledError:
            win32file.CancelIo(self._handle)
            # The buffer belongs to the system until the operation has ended.
            win32event.WaitForSingleObject(operation.hEvent, win32event.INFINITE)
            await waiting
            raise
        return win32file.GetOverlappedResult(self._handle, operation, True)

    async def send(self, body: bytes) -> None:
        operation: Any = pywintypes.OVERLAPPED()
        operation.hEvent = win32event.CreateEvent(None, True, False, None)
        try:
            win32file.WriteFile(self._handle, body, operation)
            if await self._finished(operation) != len(body):
                raise Failure(NO_PIPE)
        except pywintypes.error:
            raise Failure(NO_PIPE) from None
        finally:
            operation.hEvent.Close()

    async def receive(self) -> bytes:
        parts: list[bytes] = []
        size = 0
        while True:
            part, more = await self._part()
            parts.append(part)
            size += len(part)
            if size > MAX_REPLY:
                raise Failure("The game's reply is too large.")
            if not more:
                return b"".join(parts)

    async def _part(self) -> tuple[bytes, bool]:
        """Up to a chunk, and whether the message goes on."""
        operation: Any = pywintypes.OVERLAPPED()
        operation.hEvent = win32event.CreateEvent(None, True, False, None)
        buffer: Any = win32file.AllocateReadBuffer(CHUNK)
        try:
            code, _ = win32file.ReadFile(self._handle, buffer, operation)
            more = code == winerror.ERROR_MORE_DATA
            try:
                count = await self._finished(operation)
            except pywintypes.error as error:
                if error.winerror != winerror.ERROR_MORE_DATA:
                    raise
                more, count = True, CHUNK
            # A message longer than the buffer always fills it.
            more = more or (count == CHUNK and self._left())
            return bytes(buffer[:count]), more
        except pywintypes.error:
            raise Failure(NO_PIPE) from None
        finally:
            operation.hEvent.Close()

    def _left(self) -> bool:
        _, _, left = win32pipe.PeekNamedPipe(self._handle, 0)
        return left > 0

    def close(self) -> None:
        self._handle.Close()


class WindowsGame:
    async def find(self) -> Client:
        folder = Path(os.environ["LOCALAPPDATA"], "frontier-client-api", "registry")
        now = time.time()
        found: list[Client] = []
        for path in folder.glob("*.json"):
            try:
                client = registered(path, now)
            except (OSError, ValueError):
                continue  # being rewritten or left by a crash
            if client:
                found.append(client)
        if not found:
            raise Failure("The game is not open, or external programs are off in it.")
        if len(found) > 1:
            raise Failure("More than one game is open. Keep only one.")
        return found[0]

    async def open(self, player: Player) -> Pipe:
        if not isinstance(player, Client):
            raise TypeError("not a Windows game")
        try:
            handle: Any = win32file.CreateFile(
                player.pipe,
                win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                0,
                None,
                win32con.OPEN_EXISTING,
                win32con.FILE_FLAG_OVERLAPPED
                # The other end may learn who we are, not act as us.
                | win32con.SECURITY_SQOS_PRESENT
                | win32file.SECURITY_IDENTIFICATION,
                None,
            )
        except pywintypes.error:
            raise Failure(NO_PIPE) from None
        try:
            check_server(handle, player)
            win32pipe.SetNamedPipeHandleState(
                handle, win32pipe.PIPE_READMODE_MESSAGE, None, None
            )
            return Pipe(handle)
        except pywintypes.error:
            handle.Close()
            raise Failure(NO_PIPE) from None
        except BaseException:
            handle.Close()
            raise


class CredentialManager:
    """Grants live in the Windows Credential Manager, never in a file."""

    @staticmethod
    def _name(player: Player) -> str:
        install = hashlib.sha256(ntpath.normcase(player.install).encode()).hexdigest()
        return f"Quartermaster/{player.character_id}/{install[:16]}"

    def load(self, player: Player) -> Grant | None:
        try:
            saved: Row = win32cred.CredRead(
                self._name(player), win32cred.CRED_TYPE_GENERIC
            )
        except pywintypes.error as error:
            if error.winerror == winerror.ERROR_NOT_FOUND:
                return None
            raise Failure("Cannot read the Windows Credential Manager.") from None
        blob: bytes = saved["CredentialBlob"]
        return Grant.read(decode(blob.decode("utf-16-le").encode()), player)

    def save(self, player: Player, grant: Grant) -> None:
        try:
            win32cred.CredWrite(
                {
                    "Type": win32cred.CRED_TYPE_GENERIC,
                    "TargetName": self._name(player),
                    "CredentialBlob": json.dumps(grant.row()),
                    "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                },
                0,
            )
        except pywintypes.error:
            raise Failure("Cannot save to the Windows Credential Manager.") from None
