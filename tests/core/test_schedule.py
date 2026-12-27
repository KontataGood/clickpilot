from typing import Any

import pytest

from clickpilot.core.schedule import PeriodicSchedule, Tick

MS = 1_000_000


def test_virtual_clock_trace_preserves_phase() -> None:
    start = 2**61 + 17
    schedule = PeriodicSchedule(start_ns=start, interval_ms=50)
    assert schedule.next_ns == start + 50 * MS
    assert schedule.poll(schedule.next_ns - 1) is None
    assert schedule.poll(start + 50 * MS) == Tick(start + 50 * MS, 0)
    assert schedule.poll(start + 50 * MS) is None
    assert schedule.poll(start + 213 * MS) == Tick(start + 200 * MS, 2)
    assert schedule.next_ns == start + 250 * MS
    assert schedule.poll(start + 213 * MS) is None
    assert schedule.poll(start + 250 * MS) == Tick(start + 250 * MS, 0)


def test_no_iteration_over_missed_deadlines() -> None:
    schedule = PeriodicSchedule(start_ns=0, interval_ms=1)
    assert schedule.poll(10**18) == Tick(10**18, 10**12 - 1)
    assert schedule.next_ns == 10**18 + MS


def test_invalid_clock_does_not_advance_cursor() -> None:
    schedule = PeriodicSchedule(start_ns=0, interval_ms=86_400_000)
    assert schedule.poll(10) is None
    with pytest.raises(ValueError):
        schedule.poll(9)
    with pytest.raises(TypeError):
        schedule.poll(True)
    assert schedule.poll(86_400_000 * MS) == Tick(86_400_000 * MS, 0)


@pytest.mark.parametrize("interval", [0, -1, 86_400_001])
def test_interval_bounds(interval: int) -> None:
    with pytest.raises(ValueError):
        PeriodicSchedule(start_ns=0, interval_ms=interval)


@pytest.mark.parametrize("value", [False, 1.5, "1", None])
def test_no_implicit_coercion(value: Any) -> None:
    with pytest.raises(TypeError):
        PeriodicSchedule(start_ns=0, interval_ms=value)
    with pytest.raises(TypeError):
        PeriodicSchedule(start_ns=value, interval_ms=1)
