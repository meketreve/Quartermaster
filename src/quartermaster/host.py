"""One background process per profile, serving the panel on this computer only."""

import asyncio
import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import AsyncGenerator, Generator
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiohttp import web

from .errors import Failure, SetupFailure
from .gateway import Gateway
from .protocol import Row, decode
from .transfer import other
from .web import Features

PORT = 8751
STATIC = Path(__file__).with_name("static")
START_S = 60 if getattr(sys, "frozen", False) else 15  # a packed exe unpacks first
log = logging.getLogger(__name__)


def profile() -> Path:
    return Path.home() / ".quartermaster"


@contextmanager
def owned(home: Path) -> Generator[None]:
    """Hold the profile. Windows lets go of it even if the process is killed."""
    import msvcrt

    home.mkdir(parents=True, exist_ok=True)
    with (home / "host.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SetupFailure("running", "Quartermaster is already running.") from None
        yield


def held(home: Path) -> bool:
    if not (home / "host.lock").exists():
        return False
    try:
        with owned(home):
            return False
    except SetupFailure:
        return True


def build(
    gateway: Gateway, port: int, token: str, stop: asyncio.Event
) -> web.Application:
    app = web.Application()
    # A page elsewhere can point its own name at this address; its Host gives it away.
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def check_host(request: web.Request) -> None:
        if request.host not in hosts:
            raise web.HTTPForbidden()

    features = Features(app, gateway, check_host)

    async def run(_: web.Application) -> AsyncGenerator[None]:
        features.start(stop)
        yield
        stop.set()
        await features.stop()
        await gateway.close()

    async def status(request: web.Request) -> web.Response:
        check_host(request)
        player = gateway.player
        return web.json_response(
            {"pid": os.getpid(), "character": player.character if player else None}
        )

    async def end(request: web.Request) -> web.Response:
        check_host(request)
        given = request.headers.get("X-Quartermaster-Token", "")
        if not secrets.compare_digest(given.encode(), token.encode()):
            raise web.HTTPForbidden()
        stop.set()
        return web.json_response({"stopping": True})

    async def page(request: web.Request) -> web.FileResponse:
        check_host(request)
        index = STATIC / "index.html"
        if not index.exists():
            raise web.HTTPNotFound(
                text="Build the panel first: npm --prefix web run build"
            )
        return web.FileResponse(index, headers={"Cache-Control": "no-cache"})

    app.cleanup_ctx.append(run)
    app.router.add_get("/api/status", status)
    app.router.add_post("/api/stop", end)
    app.router.add_get("/", page)
    if (STATIC / "assets").is_dir():
        app.router.add_static("/assets", STATIC / "assets")
    return app


async def _serve(gateway: Gateway, home: Path, port: int, stop: asyncio.Event) -> None:
    token = secrets.token_hex(32)
    runner = web.AppRunner(build(gateway, port, token, stop), access_log=None)
    await runner.setup()
    note = home / "host.json"
    try:
        try:
            await web.TCPSite(runner, "127.0.0.1", port).start()
        except OSError:
            raise SetupFailure(
                "port", f"Port {port} is in use. Choose another with --port."
            ) from None
        url = f"http://127.0.0.1:{port}/"
        partial = home / "host.json.tmp"
        partial.write_text(json.dumps({"url": url, "token": token}))
        partial.replace(note)
        log.info("Panel at %s", url)
        await stop.wait()
    finally:
        note.unlink(missing_ok=True)
        await runner.cleanup()


def check_alone() -> None:
    """Shipmind's add-ons do the same work: together they would fight over it."""
    if held(other()):
        raise SetupFailure(
            "shipmind", "Shipmind is running. Stop it first: shipmind stop"
        )


def serve(gateway: Gateway, port: int, background: bool = False) -> None:
    """Run until told to stop."""
    check_alone()
    home = profile()
    with owned(home):
        if background:
            output: logging.Handler = RotatingFileHandler(
                home / "host.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8"
            )
        else:
            output = logging.StreamHandler()
        logging.basicConfig(
            level=logging.INFO,
            handlers=[output],
            format="%(asctime)s %(levelname)s %(message)s",
        )

        async def main() -> None:
            stop = asyncio.Event()
            loop = asyncio.get_running_loop()

            def end(*_: object) -> None:
                loop.call_soon_threadsafe(stop.set)

            for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
                if number := getattr(signal, name, None):
                    signal.signal(number, end)
            await _serve(gateway, home, port, stop)

        asyncio.run(main())


# From other processes


def _ask(path: str, stop: bool = False) -> Row:
    note = decode((profile() / "host.json").read_bytes())
    request = urllib.request.Request(
        str(note["url"]) + path,
        method="POST" if stop else "GET",
        headers={"X-Quartermaster-Token": str(note["token"])} if stop else {},
    )
    # Straight to this computer, whatever proxy the system uses.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=3) as reply:
        return {**decode(reply.read()), "url": note["url"]}


UNREACHED = (OSError, ValueError, KeyError, Failure, urllib.error.URLError)


def status() -> Row:
    if not held(profile()):
        return {"state": "stopped"}
    try:
        return {"state": "running", **_ask("api/status")}
    except UNREACHED:
        return {"state": "starting or not answering"}


def stop() -> Row:
    deadline = time.monotonic() + 90  # a job being confirmed is not cut short
    while held(profile()):
        try:
            _ask("api/stop", stop=True)
        except UNREACHED:
            pass
        if time.monotonic() > deadline:
            raise SetupFailure("stop", "Quartermaster did not stop in time.")
        time.sleep(0.2)
    return {"state": "stopped"}


def start(port: int) -> Row:
    """Start in the background and wait until the panel answers."""
    if held(profile()):
        raise SetupFailure("running", "Quartermaster is already running.")
    check_alone()
    home = profile()
    home.mkdir(parents=True, exist_ok=True)
    frozen = getattr(sys, "frozen", False)
    child = subprocess.Popen(
        [sys.executable, *([] if frozen else ["-m", "quartermaster"])]
        + ["run", "--background", "--port", str(port)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=home,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        # A packed exe must unpack its own copy to outlive this one.
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
    )
    deadline = time.monotonic() + START_S
    while time.monotonic() < deadline and child.poll() is None:
        now = status()
        if now["state"] == "running":
            return now
        time.sleep(0.1)
    raise SetupFailure(
        "start",
        f"Quartermaster did not start. See {home / 'host.log'}, "
        "or run: quartermaster run",
    )
