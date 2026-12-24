"""Send pictures no faster than the terminal shows them, and as good as that allows."""

from __future__ import annotations

from dataclasses import dataclass

from lazylerobot.media.kitty import Colours


@dataclass(frozen=True)
class Quality:
    scale: float
    colours: Colours


SHARP = Quality(1.0, Colours.EXACT)
MOVING = (
    Quality(1.0, Colours.FINE),
    Quality(1.0, Colours.PALETTE),
    Quality(0.7, Colours.PALETTE),
    Quality(0.5, Colours.PALETTE),
)
"""For pictures that move, best first. Below the last, fewer pictures are shown instead:
a picture that cannot be recognised is of no use."""


@dataclass
class Pacer:
    """One picture is under way at a time; the terminal's answer says it has arrived.

    How long that takes, beyond the round trip of an empty message, sets the quality of
    moving pictures.
    """

    slow: float = 0.12
    """Seconds for one picture beyond which the next ones are made smaller."""
    fast: float = 0.05
    patience: int = 10
    """Fast pictures in a row before a better quality is tried again."""
    timeout: float = 1.0
    unanswered_interval: float = 0.1
    """Seconds between pictures for a terminal that never answers."""

    round_trip: float | None = None
    """Measured before the first picture, since pictures take time of their own."""
    level: int = 0
    _fast_ones: int = 0
    _sent: float | None = None
    _answers: bool | None = None

    @property
    def quality(self) -> Quality:
        return MOVING[self.level]

    def ready(self, now: float) -> bool:
        if self._sent is None:
            return True
        limit = self.unanswered_interval if self._answers is False else self.timeout
        if now - self._sent < limit:
            return False
        if self._answers is None:
            self._answers = False
        self._sent = None
        return True

    def sent(self, now: float) -> None:
        self._sent = now

    def answered(self, now: float) -> None:
        if self._sent is None:
            return
        took, self._sent, self._answers = now - self._sent, None, True
        self.round_trip = took if self.round_trip is None else min(self.round_trip, took)
        sending = took - self.round_trip
        self._fast_ones = self._fast_ones + 1 if sending < self.fast else 0
        if sending > self.slow:
            self.level = min(len(MOVING) - 1, self.level + 1)
        elif self._fast_ones >= self.patience:
            self.level, self._fast_ones = max(0, self.level - 1), 0
