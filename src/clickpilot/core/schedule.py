"""Logical deadlines in integer nanoseconds, independent of the wake-up mechanism."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Tick:
    due_ns: int
    skipped: int


class PeriodicSchedule:
    """Single-consumer cursor. A late poll consumes at most one actionable tick."""

    def __init__(self, *, start_ns: int, interval_ms: int) -> None:
        if type(start_ns) is not int or type(interval_ms) is not int:
            raise TypeError("Expected integer timestamps and intervals")
        if not 1 <= interval_ms <= 86_400_000:
            raise ValueError("Interval must be between 1 ms and 24 hours")
        self._period = interval_ms * 1_000_000
        self._last_seen = start_ns
        self._next = start_ns + self._period

    @property
    def next_ns(self) -> int:
        return self._next

    @property
    def last_seen_ns(self) -> int:
        """Latest accepted clock reading, including polls before the next tick."""
        return self._last_seen

    def poll(self, now_ns: int) -> Tick | None:
        if type(now_ns) is not int:
            raise TypeError("Expected integer nanoseconds")
        if now_ns < self._last_seen:
            raise ValueError("Monotonic time moved backwards")
        self._last_seen = now_ns
        if now_ns < self._next:
            return None

        skipped = (now_ns - self._next) // self._period
        due = self._next + skipped * self._period
        self._next = due + self._period
        return Tick(due, skipped)
