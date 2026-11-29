"""Kitchen timers, kept in memory. Plain code, no AI involved."""

import time
from collections.abc import Callable
from dataclasses import dataclass

_UNIT_SECONDS = {
    **dict.fromkeys(["s", "sec", "secs", "second", "seconds"], 1),
    **dict.fromkeys(["m", "min", "mins", "minute", "minutes"], 60),
    **dict.fromkeys(["h", "hr", "hrs", "hour", "hours"], 3600),
}


def parse_duration(amount: str, unit: str) -> float:
    """Turn e.g. ("1.5", "min") into seconds (90.0)."""
    multiplier = _UNIT_SECONDS.get(unit.lower())
    if multiplier is None:
        raise ValueError(f"I don't know the unit '{unit}'. Try sec, min or hours.")
    value = float(amount)
    if value <= 0:
        raise ValueError("A timer needs a time greater than zero.")
    return value * multiplier


@dataclass
class Timer:
    name: str
    ends_at: float


class TimerManager:
    """Tracks running timers. The clock is passed in so tests can fake time."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._timers: dict[str, Timer] = {}

    def start(self, seconds: float, name: str | None = None) -> Timer:
        if name is None:
            name = self._next_default_name()
        timer = Timer(name=name, ends_at=self._clock() + seconds)
        self._timers[name] = timer  # same name replaces the old timer
        return timer

    def list_timers(self) -> list[tuple[str, float]]:
        now = self._clock()
        soonest_first = sorted(self._timers.values(), key=lambda t: t.ends_at)
        return [(t.name, max(0.0, t.ends_at - now)) for t in soonest_first]

    def cancel(self, name: str) -> bool:
        return self._timers.pop(name, None) is not None

    def pop_expired(self) -> list[str]:
        now = self._clock()
        done = [t.name for t in self._timers.values() if t.ends_at <= now]
        for name in done:
            del self._timers[name]
        return done

    def _next_default_name(self) -> str:
        n = 1
        while f"timer {n}" in self._timers:
            n += 1
        return f"timer {n}"
