"""Send pictures no faster than the terminal shows them, and as sharp as that allows."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Pacer:
    """One picture is under way at a time; the terminal's answer says it has arrived.

    How long that takes, beyond the round trip of an empty message, sets the resolution
    of moving pictures.
    """

    target: float = 1 / 15
    """Seconds a moving picture may take."""
    smallest: float = 0.2
    timeout: float = 1.0
    unanswered_interval: float = 0.1
    """Seconds between pictures for a terminal that never answers."""

    scale: float = 1.0
    round_trip: float | None = None
    """Measured before the first picture, since pictures take time of their own."""
    _sent: float | None = None
    _answers: bool | None = None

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
        if sending > self.target * 1.5:
            self.scale = max(self.smallest, self.scale * 0.7)
        elif sending < self.target * 0.6:
            self.scale = min(1.0, self.scale * 1.1)
