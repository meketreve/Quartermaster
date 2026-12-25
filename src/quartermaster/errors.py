"""What can go wrong, in words safe to show: never a token or a raw reply."""


class Failure(Exception):
    """Base of every expected failure."""


class SetupFailure(Failure):
    """Something the player has to fix. `reason` is stable for scripts."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class Refused(Failure):
    """The game understood the command and said no."""


class Denied(Failure):
    """The saved authorization does not cover this."""


class GrantRejected(Failure):
    """The game no longer accepts the saved authorization."""


class RateLimited(Failure):
    """Too many requests in one second."""


class SessionChanged(Failure):
    """Another character or game window took over."""
