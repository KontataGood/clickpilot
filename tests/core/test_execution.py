from dataclasses import FrozenInstanceError

import pytest

from clickpilot.core.execution import Run
from clickpilot.core.lifecycle import RunState as S


def assert_closed(run: Run, expected: S) -> None:
    before = run.events
    assert run.status.state is expected and expected.terminal
    assert sum(event.state.terminal for event in before) == 1
    assert [event.seq for event in before] == list(
        range(run.dropped + 1, run.status.seq + 1)
    )
    assert all(event.run_id == "r1" for event in before)
    assert all(a.at_ns <= b.at_ns for a, b in zip(before, before[1:]))
    assert run.cancel(999) is run.status
    trace: list[int] = []
    assert not run.dispatch(lambda: trace.append(1), now_ns=1000)
    assert not trace
    for command in (run.approve, run.reject, run.complete):
        with pytest.raises(ValueError):
            command(1001)
    assert run.events == before


def test_approval_gate_and_success() -> None:
    run = Run("r1", now_ns=1)
    trace: list[int] = []
    assert not run.dispatch(lambda: trace.append(0), now_ns=1)
    with pytest.raises(ValueError):
        run.complete(1)
    run.approve(2)
    with pytest.raises(ValueError):
        run.approve(2)
    with pytest.raises(ValueError):
        run.reject(2)
    assert run.dispatch(lambda: trace.append(1), now_ns=3)
    assert trace == [1]
    result = run.complete(4)
    assert (result.attempts, result.succeeded, result.errors) == (1, 1, 0)
    assert [e.code for e in run.events] == [
        "validated",
        "consent_required",
        "approved",
        "attempt",
        "succeeded",
        "completed",
    ]
    assert_closed(run, S.COMPLETED)


@pytest.mark.parametrize("reason", ["declined", "expired", "withdrawn"])
def test_before_start(reason: str) -> None:
    run = Run("r1", now_ns=0)
    if reason == "withdrawn":
        run.cancel(1)
    else:
        run.reject(1, expired=reason == "expired")
    assert run.status.code == reason and run.status.attempts == 0
    assert_closed(run, S.REJECTED)


def test_cancel_while_waiting_never_dispatches() -> None:
    run = Run("r1", now_ns=1)
    run.approve(5)
    result = run.cancel(2)
    assert result.at_ns == 5 and result.attempts == 0
    assert [e.state for e in run.events[-2:]] == [S.STOPPING, S.CANCELLED]
    assert_closed(run, S.CANCELLED)


@pytest.mark.parametrize("fail", [True, False])
def test_cancel_in_flight_closes_gate_before_return(fail: bool) -> None:
    run = Run("r1", now_ns=0)
    run.approve(0)
    trace: list[str] = []

    def current() -> None:
        trace.append("current")
        assert not run.dispatch(lambda: trace.append("nested"), now_ns=1)
        with pytest.raises(RuntimeError):
            run.complete(1)
        stopped = run.cancel(3)
        assert stopped.state is S.STOPPING
        assert run.cancel(4) is stopped
        assert not run.dispatch(lambda: trace.append("late"), now_ns=4)
        if fail:
            raise OSError("private payload")

    accepted = run.dispatch(current, now_ns=1)
    assert trace == ["current"] and accepted is not fail
    assert run.status.attempts == 1 and run.status.succeeded == int(not fail)
    assert run.status.errors == int(fail)
    assert "private payload" not in repr(run.events)
    assert_closed(run, S.FAILED if fail else S.CANCELLED)


def test_failure_is_sanitized_and_not_retried() -> None:
    run = Run("r1", now_ns=0)
    run.approve(1)

    def fail() -> None:
        raise ValueError("secret")

    assert not run.dispatch(fail, now_ns=2)
    assert run.status.code == "handler_failed" and run.status.errors == 1
    assert "secret" not in repr(run.events)
    assert_closed(run, S.FAILED)


def test_stale_time_cannot_mutate_or_dispatch() -> None:
    run = Run("r1", now_ns=1)
    run.approve(10)
    before = run.events
    with pytest.raises(ValueError):
        run.dispatch(lambda: pytest.fail("unexpected dispatch"), now_ns=9)
    with pytest.raises(TypeError):
        run.complete(True)
    assert run.events == before


def test_bounded_history_preserves_counts_and_terminal_snapshot() -> None:
    run = Run("r1", now_ns=0)
    run.approve(0)
    for i in range(100):
        assert run.dispatch(lambda: None, now_ns=i)
    run.complete(100)
    assert run.status.succeeded == 100
    assert len(run.events) == 64 and run.dropped == 140
    with pytest.raises(FrozenInstanceError):
        setattr(run.status, "seq", 0)
    assert_closed(run, S.COMPLETED)
