"""The authorization the player gives in the game, one per character."""

from dataclasses import dataclass, field
from typing import Protocol, cast

from .errors import Failure
from .protocol import PAIR_S, Channel, Link, Player, Row

PROGRAM = "Quartermaster"
# Everything the panels use. The wallet is left out on purpose.
SCOPES = (
    "observe",
    "nav",
    "ship",
    "industry",
    "cargo",
    "build",
    "fleet",
    "social",
    "combat",
    "ui",
)


@dataclass(frozen=True)
class Grant:
    character: str
    token: str = field(repr=False)
    scopes: tuple[str, ...]

    @classmethod
    def read(cls, row: Row, player: Player) -> "Grant":
        token, scopes = row.get("token"), row.get("scopes")
        if (
            row.get("character") != player.character
            or not isinstance(token, str)
            or not token
            or not isinstance(scopes, list)
        ):
            raise Failure("The authorization is not valid for this character.")
        return cls(player.character, token, tuple(map(str, cast(list[object], scopes))))

    def row(self) -> Row:
        """What the store keeps."""
        return {**self.auth(), "scopes": list(self.scopes)}

    def auth(self) -> Row:
        return {"character": self.character, "token": self.token}


class Game(Protocol):
    async def find(self) -> Player:
        """The one character that is in the game now."""
        ...

    async def open(self, player: Player) -> Channel: ...


class Vault(Protocol):
    def load(self, player: Player) -> Grant | None: ...
    def save(self, player: Player, grant: Grant) -> None: ...


async def pair(game: Game, vault: Vault, scopes: tuple[str, ...] = SCOPES) -> Row:
    """Ask in the game. The player has about a minute to answer."""
    player = await game.find()
    channel = await game.open(player)
    try:
        link = Link(channel)
        await link.greet()
        receipt = await link.ask(
            "pair",
            PAIR_S,
            program=PROGRAM,
            character=player.character,
            scopes=list(scopes),
        )
    finally:
        channel.close()
    grant = Grant.read(receipt, player)
    if not set(grant.scopes) <= set(scopes):
        raise Failure("The game granted something that was not asked for.")
    vault.save(player, grant)
    return {
        "paired": player.character,
        "granted": list(grant.scopes),
        "declined": [s for s in scopes if s not in grant.scopes],
    }
