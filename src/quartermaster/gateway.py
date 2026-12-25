"""Every reading and action goes through here.

Nothing is sampled on a schedule: the game answers from the thread that draws
it, so each request costs frames. Work is split into lanes, one connection
each, so that a reading that takes seconds holds back only its own lane.
"""

import asyncio
import copy
import json
from dataclasses import dataclass, field

from .access import Game, Grant, Vault
from .errors import (
    Denied,
    Failure,
    GrantRejected,
    RateLimited,
    Refused,
    SessionChanged,
)
from .protocol import Call, Link, Player, Row

# The game admits 20 requests a second per connection, and a batch counts as
# one more than what it holds.
BATCH = 8
READ_S = 15.0
# Seconds each, so they travel alone and in a lane of their own.
SLOW = frozenset({"list_recipes"})
SLOW_LANE = "slow"
SLOW_S = 20.0
# The game can take over half a minute to confirm these. Giving up sooner
# would report a failure for something that was done.
ACTION_S = {"start_job": 60.0, "collect_output": 60.0, "refuel": 60.0}

ANSWERS = (Denied, Refused, GrantRejected, RateLimited)
BROKEN = (Failure, OSError, EOFError, ValueError, RecursionError, TimeoutError)


@dataclass
class _Lane:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    link: Link | None = None
    player: Player | None = None
    grant: Grant | None = None

    def close(self) -> None:
        if self.link:
            self.link.channel.close()
        self.link = None


def _reason(error: BaseException, scope: str) -> str:
    match error:
        case Denied():
            text = str(error)
            return f"{scope} access denied." if text == "permission denied" else text
        case GrantRejected():
            return "Grant rejected or revoked. Run: quartermaster pair"
        case SessionChanged():
            return "Game session changed."
        case RateLimited():
            return "Game rate limit reached."
        case _:
            return "Game connection unavailable."


class Gateway:
    def __init__(self, game: Game, vault: Vault) -> None:
        self.game = game
        self.vault = vault
        self.player: Player | None = None  # the last one seen
        self._lanes: dict[str, _Lane] = {}
        self._reading: dict[str, asyncio.Task[Row]] = {}
        self._actions = 0

    async def authorize(self, scope: str) -> tuple[Player, Grant]:
        player = await self.game.find()
        self.player = player
        grant = await asyncio.to_thread(self.vault.load, player)
        if grant is None or scope not in grant.scopes:
            raise Denied(f"Waiting for saved {scope} access. Run: quartermaster pair")
        return player, grant

    async def connect(self, player: Player) -> Link:
        channel = await self.game.open(player)
        try:
            link = Link(channel)
            await link.greet()
            if await self.game.find() != player:
                raise SessionChanged("Game session changed.")
            return link
        except BaseException:
            channel.close()
            raise

    async def close(self) -> None:
        pending = list(self._reading.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for lane in self._lanes.values():
            lane.close()

    async def _ready(self, lane: _Lane, scope: str) -> tuple[Link, Row]:
        """The lane's connection, reopened when the game or the grant changed."""
        player, grant = await self.authorize(scope)
        if lane.link is None or (lane.player, lane.grant) != (player, grant):
            lane.close()
            lane.link = await self.connect(player)
            lane.player, lane.grant = player, grant
        return lane.link, grant.auth()

    def _lane(self, name: str) -> _Lane:
        return self._lanes.setdefault(name, _Lane())

    # Reading

    async def read_commands(self, calls: list[Call]) -> Row:
        return await self.read_commands_scoped(calls)

    async def read_commands_scoped(
        self, calls: list[Call], scope: str = "observe"
    ) -> Row:
        """{"available", "reason", "commands": {name: {"ok", "result"|"error"}}}"""
        replies, reason = await self._shared(calls, scope)
        names = [name for name, _ in calls]
        return {
            "available": reason is None,
            "reason": reason,
            "commands": dict(zip(names, replies, strict=False)),
        }

    async def read_recipes_for_modules(self, module_ids: list[int]) -> Row:
        calls: list[Call] = [("list_recipes", {"module_id": m}) for m in module_ids]
        replies, reason = await self._shared(calls, "observe")
        ids = [str(m) for m in module_ids]
        return {
            "available": reason is None,
            "reason": reason,
            "modules": dict(zip(ids, replies, strict=False)),
        }

    async def _shared(
        self, calls: list[Call], scope: str
    ) -> tuple[list[Row], str | None]:
        """Whoever asks the same while it is being read gets the same answer.

        Not across an action, which can change what was read before it.
        """
        key = json.dumps([self._actions, scope, calls], sort_keys=True)
        task = self._reading.get(key)
        joined = task is not None
        if task is None:
            task = asyncio.create_task(self._read(calls, scope))
            self._reading[key] = task
            task.add_done_callback(lambda _: self._reading.pop(key, None))
        # One caller giving up must not take the answer from the others.
        got = await asyncio.shield(task)
        if joined:
            got = copy.deepcopy(got)  # callers add to what they receive
        return got["replies"], got["reason"]

    async def _read(self, calls: list[Call], scope: str) -> Row:
        reason: str | None = None
        for _ in range(2):  # reading twice is harmless
            try:
                return {"replies": await self._read_all(calls, scope), "reason": None}
            except BROKEN as error:
                reason = _reason(error, scope)
                if isinstance(error, (*ANSWERS, SessionChanged)):
                    break
        return {"replies": [], "reason": reason}

    async def _read_all(self, calls: list[Call], scope: str) -> list[Row]:
        frames: list[list[Call]] = []
        for call in calls:
            last = frames[-1] if frames else None
            if (
                last is None
                or call[0] in SLOW
                or last[0][0] in SLOW
                or len(last) >= BATCH
            ):
                frames.append([call])
            else:
                last.append(call)
        replies: list[Row] = []
        for frame in frames:
            slow = frame[0][0] in SLOW
            lane = self._lane(SLOW_LANE if slow else scope)
            # Released between messages: others need not wait for the whole list.
            async with lane.lock:
                try:
                    link, auth = await self._ready(lane, scope)
                    found = await link.read_many(
                        auth, frame, SLOW_S if slow else READ_S
                    )
                except BaseException:
                    # Cancelled included: a late reply would answer the next one.
                    lane.close()
                    raise
            for reply in found:
                if not isinstance(reply, Failure):
                    replies.append({"ok": True, "result": reply})
                elif isinstance(reply, ANSWERS):
                    replies.append({"ok": False, "error": str(reply)})
                else:
                    raise reply
        return replies

    # Acting

    async def run_command(self, command: str, arguments: Row) -> Row:
        return await self.run_command_scoped(command, arguments)

    async def run_command_scoped(
        self,
        command: str,
        arguments: Row,
        scope: str = "observe",
        readback: list[Call] | None = None,
    ) -> Row:
        """Do one thing once. Never repeated: it may have happened unseen."""
        lane = self._lane(scope)
        self._actions += 1
        try:
            async with lane.lock:
                try:
                    link, auth = await self._ready(lane, scope)
                except BROKEN as error:
                    lane.close()
                    return {"ok": False, "error": _reason(error, scope)}
                except BaseException:
                    lane.close()
                    raise
                result = await self._act(lane, link, auth, (command, arguments))
        finally:
            self._actions += 1
        state = None
        if readback and lane.link:
            state = await self.read_commands_scoped(readback, scope)
        return {
            "ok": result["ok"],
            "command": command,
            "result": result,
            "state": state,
        }

    @staticmethod
    async def _act(lane: _Lane, link: Link, auth: Row, call: Call) -> Row:
        try:
            done = await link.call(auth, call, ACTION_S.get(call[0], 10.0))
            return {"ok": True, "result": done}
        except ANSWERS as error:
            return {"ok": False, "error": str(error)}
        except TimeoutError:
            lane.close()
            return {
                "ok": False,
                "error": "timeout (command may have been applied; refresh)",
            }
        except BROKEN:
            lane.close()
            return {
                "ok": False,
                "error": "unavailable (command may have been applied; refresh)",
            }
        except BaseException:
            lane.close()
            raise
