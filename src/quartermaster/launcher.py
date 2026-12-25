"""What the Windows executable does: a double click for players, or a command."""

import asyncio
import sys
import webbrowser

from . import cli, host, overlay
from .access import SCOPES, pair
from .errors import Failure, SetupFailure


async def paired() -> None:
    game, vault = cli.game()
    player = await game.find()
    grant = vault.load(player)
    if grant and set(SCOPES) <= set(grant.scopes):
        return
    print(f"Vai aparecer um pedido de acesso no jogo para {player.character}.")
    await asyncio.to_thread(input, "Aperte Enter aqui e depois aprove no jogo... ")
    await pair(game, vault)


def prepare() -> str:
    """Pair when needed, start the host and return the panel's address."""
    asyncio.run(paired())
    report = host.status()
    if report["state"] != "running":
        report = host.start(host.PORT)
    return str(report["url"])


def interactive() -> int:
    print("Quartermaster para EVE Frontier\n")
    while True:
        try:
            url = prepare()
            break
        except Failure as error:
            print(f"\n{error}")
        except (OSError, ValueError, TimeoutError):
            print("\nNão consegui falar com o jogo.")
        print("Abra o EVE Frontier, entre com um personagem e tente de novo.")
        if input("Enter para tentar, S para sair: ").strip().lower() == "s":
            return 1
    webbrowser.open(url)
    print(f"\nPainel aberto em {url}")
    while True:
        choice = input("\nO = overlay no jogo | P = abrir painel | S = sair: ")
        match choice.strip().lower():
            case "o":
                print("Overlay aberto. Feche a janela dele para voltar aqui.")
                try:
                    overlay.run(url, host.profile() / "overlay-profile")
                except (SetupFailure, OSError) as error:
                    print(error)
            case "p":
                webbrowser.open(url)
            case "s":
                host.stop()
                return 0
            case _:
                pass


def main() -> int:
    if sys.argv[1:]:
        return cli.main()
    try:
        return interactive()
    except (KeyboardInterrupt, EOFError):
        return 0
