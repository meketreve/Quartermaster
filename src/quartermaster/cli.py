"""The `quartermaster` command."""

import argparse
import asyncio
import json
import sys
import webbrowser
from typing import Any

from . import clientsettings, host, overlay, transfer
from .access import SCOPES, Game, Vault, pair
from .errors import Failure, SetupFailure
from .gateway import Gateway
from .protocol import Row


def game() -> tuple[Game, Vault]:
    if sys.platform != "win32":
        raise SetupFailure("system", "Quartermaster runs on Windows only.")
    from .windows import CredentialManager, WindowsGame

    return WindowsGame(), CredentialManager()


async def doctor(source: Game, vault: Vault) -> Row:
    """Say what works, one step at a time, without asking the player anything."""
    player = await source.find()
    link = await Gateway(source, vault).connect(player)
    link.channel.close()
    grant = vault.load(player)
    report: Row = {"game": "answering", "character": player.character}
    if grant is None:
        return {**report, "access": "missing", "next": "quartermaster pair"}
    missing = [s for s in SCOPES if s not in grant.scopes]
    return {**report, "access": "saved", "missing": missing}


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="quartermaster",
        description="Production, upkeep and an overlay for EVE Frontier.",
    )
    commands: Any = top.add_subparsers(dest="command", metavar="COMMAND", required=True)
    for name, text in (
        ("start", "start in the background"),
        ("restart", "stop it, then start it again"),
        ("run", "run here until Ctrl+C"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--port", type=int, default=host.PORT)
        if name == "run":
            command.add_argument(
                "--background", action="store_true", help=argparse.SUPPRESS
            )
    commands.add_parser("stop", help="stop it and its automations")
    commands.add_parser("status", help="whether it runs, and where the panel is")
    commands.add_parser("open", help="open the panel in the browser")
    commands.add_parser("pair", help="ask for access in the game")
    commands.add_parser("doctor", help="check the game and the saved access")
    bring = commands.add_parser(
        "import-quartermaster",
        help="copy lists, notes and settings from Quartermaster, everything switched off",
    )
    bring.add_argument("--replace", action="store_true", help="overwrite what is here")
    window = commands.add_parser("overlay", help="open the panel over the game")
    window.add_argument("--click-through", action=argparse.BooleanOptionalAction)
    window.add_argument("--game-only", action=argparse.BooleanOptionalAction)
    clientsettings.add_parser(commands)
    return top


def _url() -> str:
    url = host.status().get("url")
    if not url:
        raise SetupFailure("stopped", "Start it first: quartermaster start")
    return str(url)


def run(args: argparse.Namespace) -> Row | None:
    match args.command:
        case "run":
            host.serve(Gateway(*game()), args.port, args.background)
        case "start":
            return host.start(args.port)
        case "restart":
            host.stop()
            return host.start(args.port)
        case "stop":
            return host.stop()
        case "status":
            return host.status()
        case "open":
            webbrowser.open(_url())
        case "pair":
            print("Approve the request in the game (about a minute).", file=sys.stderr)
            return asyncio.run(pair(*game()))
        case "doctor":
            return asyncio.run(doctor(*game()))
        case "import-quartermaster":
            return transfer.bring(host.profile(), replace=args.replace)
        case "overlay":
            home = host.profile() / "overlay-profile"
            overlay.run(_url(), home, args.click_through, args.game_only)
        case _:
            return clientsettings.command(args)
    return None


def main() -> int:
    args = parser().parse_args()
    try:
        result = run(args)
    except SetupFailure as error:
        print(error, file=sys.stderr)
        return 1
    except (Failure, OSError, EOFError, TimeoutError) as error:
        text = str(error) if isinstance(error, Failure) else ""
        print(text or "The game did not answer.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    if result is not None:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0
