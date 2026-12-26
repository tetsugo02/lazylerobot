"""Send pictures no faster than the terminal shows them, and as good as that allows."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Literal

from lazylerobot.media.kitty import Colours

Asks = Literal["always", "once", "never"]
"""When the terminal can be asked whether a picture has arrived: after each one, before and
after the first one only, or not at all."""


@dataclass(frozen=True)
class Quality:
    scale: float
    colours: Colours
    cost: float = 1.0
    """Roughly how much there is to send, compared with the last of ``MOVING``."""


SHARP = Quality(1.0, Colours.EXACT)
MOVING = (
    Quality(1.0, Colours.FINE, 6.3),
    Quality(1.0, Colours.PALETTE, 2.6),
    Quality(0.7, Colours.PALETTE, 1.6),
    Quality(0.5, Colours.PALETTE, 1.0),
)
"""For pictures that move, best first. Below the last, fewer pictures are shown instead:
a picture that cannot be recognised is of no use."""

REMOTE_START = 2
"""The first quality over SSH, before it is known how fast the connection is."""


@dataclass
class Pacer:
    """Measures the connection by the terminal's answers, one for each picture.

    The next picture is sent when those before it should have left, not only when they have
    arrived: the way there and back can take longer than the picture itself. The quality of
    moving pictures is the best that takes no longer than ``target`` to send.
    """

    remote: bool = False
    asks: Asks = "always"
    careful: float = 0.7
    """The part of the measured speed that is used when it is measured only once. Everything
    else on the screen has to be sent, too."""
    target: float = 0.05
    ahead: float = 0.02
    """Seconds before the connection is free at which the next picture may be sent."""
    most: int = 8
    """Pictures under way at a time."""
    timeout: float = 1.0
    """Seconds after which a terminal that has not answered yet is taken for one that never does."""
    patience: float = 4.0
    """The same for one that has answered before: its connection is slow."""
    unanswered_interval: float = 0.1
    """Seconds between pictures for a terminal that never answers."""

    round_trip: float | None = None
    """Measured before the first picture, since pictures take time of their own."""
    rate: float | None = None
    """Bytes in a second."""
    level: int = field(init=False)
    _under_way: deque[tuple[float, int]] = field(default_factory=deque)
    """When each picture was sent, and its size."""
    _samples: deque[tuple[int, float]] = field(default_factory=lambda: deque(maxlen=6))
    """The size of the last pictures, and the seconds each took."""
    _sizes: dict[int, int] = field(default_factory=dict)
    """How large the last picture of each quality was."""
    _sent: float = float("-inf")
    _answered: float = float("-inf")
    _free: float = float("-inf")
    """When everything should have left."""
    _answers: bool | None = None
    _began: float | None = None
    """When the first picture began to arrive, if only that one is timed."""

    def __post_init__(self) -> None:
        self.level = REMOTE_START if self.remote else 0
        if self.asks == "never":
            self._expect_no_answers()

    def _expect_no_answers(self) -> None:
        self._answers = False
        if self.remote:  # nobody will say when it is too much
            self.level = len(MOVING) - 1

    @property
    def _is_measured(self) -> bool:
        """Whether all that will be known of the connection is known."""
        return self.asks == "once" and self.rate is not None

    @property
    def wants_answer(self) -> bool:
        """Whether the terminal is to be asked after what has just been sent."""
        if self.asks == "always":
            return True
        return self.asks == "once" and self.rate is None and self._answers is not False

    @property
    def quality(self) -> Quality:
        return MOVING[self.level]

    def seconds(self, size: int) -> float:
        """How long it takes to send this much; 0 while that is not known."""
        return size / self.rate if self.rate else 0.0

    def ready(self, now: float) -> bool:
        if self._answers is False:
            return now - self._sent >= self.unanswered_interval
        if self._is_measured:
            return self._free - now <= self.ahead
        if not self._under_way:
            return True
        expected = self.seconds(sum(size for _, size in self._under_way))
        answers = self.round_trip is not None or self._began is not None
        limit = self.patience if answers else self.timeout
        if now - self._under_way[0][0] >= limit + 2 * expected:
            self._under_way.clear()
            if self.round_trip is None:
                self._expect_no_answers()
            return True
        if self.rate is None or len(self._under_way) >= self.most:
            return False
        return self._free - now <= self.ahead

    def wait(self, now: float) -> float | None:
        """Seconds until the connection is free enough, when that can be told."""
        if self._is_measured:
            return max(0.0, self._free - self.ahead - now)
        if self._answers and self.rate is not None and len(self._under_way) < self.most:
            return max(0.0, self._free - self.ahead - now)
        return None

    def sent(self, now: float, size: int, level: int | None = None) -> None:
        """``level`` is that of a moving picture, whose size tells what others would take."""
        self._sent = now
        self._free = max(now, self._free) + self.seconds(size)
        if level is not None:
            self._sizes[level] = size
        if self._is_measured:
            self._choose()
        else:
            self._under_way.append((now, size))

    def answered(self, now: float) -> None:
        if self.asks == "once":
            self._time_the_first(now)
            return
        if self._answers is False:  # it does answer, only late: start again with measuring
            self._under_way.clear()
        self._answers = True
        if not self._under_way:
            return
        sent, size = self._under_way.popleft()
        took = now - sent
        self.round_trip = took if self.round_trip is None else min(self.round_trip, took)
        # It could not start before the one ahead of it was through.
        self._samples.append((size, max(0.001, now - max(sent + self.round_trip, self._answered))))
        self._answered = now
        self.rate = sum(n for n, _ in self._samples) / sum(t for _, t in self._samples)
        rest = self.seconds(sum(size for _, size in self._under_way))
        self._free = now - self.round_trip + rest
        self._choose()

    def _time_the_first(self, now: float) -> None:
        """The answer before the picture says when it began to arrive, and the one after it
        when it was through. How long the way is makes no difference."""
        if self._began is None:
            self._began = now
        elif self._under_way and self._answers is not False:
            _, size = self._under_way.popleft()
            self.rate = self.careful * size / max(0.001, now - self._began)
            self._free = now
            self._choose()

    def _choose(self) -> None:
        if not self._sizes:
            return
        known = min(self._sizes, key=lambda level: abs(level - self.level))
        for level, quality in enumerate(MOVING):
            guess = self._sizes[known] * quality.cost / MOVING[known].cost
            seconds = self.seconds(self._sizes.get(level, round(guess)))
            # A better quality has to fit well, so that it does not go back and forth.
            if seconds <= self.target * (0.8 if level < self.level else 1.0):
                self.level = level
                return
        self.level = len(MOVING) - 1
