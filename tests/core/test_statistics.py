import gc

import pytest

from clickpilot.core.actions import ActionKey, ActionPreview, ActionSpec
from clickpilot.core.arbiter import RunArbiter, StaleCommand
from clickpilot.core.lifecycle import RunEvent
from clickpilot.core.lifecycle import RunState as S
from clickpilot.core.registry import ActionRegistry, Factory, Handler, Registration

T = 1_000_000
G = frozenset({"trace.local"})
KEY = ActionKey("test.counter", 1)
N = 10_000


def owner(factory: Factory) -> RunArbiter:
    spec = ActionSpec(KEY, (), G, 2)
    return RunArbiter("stats", ActionRegistry([Registration(spec, factory)]))


def start(a: RunArbiter, n: int, budget: int = 2 * N) -> str:
    return a.start(
        n, [(KEY, {})], rounds=N, interval_ms=1, grants=G, budget=budget, now_ns=0
    ).run_id


@pytest.mark.parametrize("mode", ["complete", "cancel", "handler", "factory"])
def test_eviction_and_terminal_snapshot(mode: str) -> None:
    calls = 0

    def factory(_: ActionPreview) -> Handler:
        if mode == "factory" and calls == N - 1:
            raise ValueError

        def act() -> None:
            nonlocal calls
            calls += 1
            if mode == "handler" and calls == N:
                raise ValueError

        return act

    a = owner(factory)
    k = start(a, 1)
    origin = 91 * T
    a.approve(k, origin)
    for i in range(1, N):
        event = a.poll(k, origin + 2 * i * T, grants=G)
        assert event.attempts == event.succeeded == calls == i
        assert event.duration_ns == 2 * i * T
    now = origin + 2 * N * T
    last = a.cancel(k, now) if mode == "cancel" else a.poll(k, now, grants=G)
    assert (
        last.state
        is {
            "complete": S.COMPLETED,
            "cancel": S.CANCELLED,
            "handler": S.FAILED,
            "factory": S.FAILED,
        }[mode]
    )
    assert last.errors == int(mode in ("handler", "factory"))
    assert last.succeeded == N - int(mode != "complete")
    assert last.attempts == calls == N - int(mode in ("cancel", "factory"))
    assert a.cancel(k, now + T) is last
    assert a.poll(k, now + 2 * T, grants=G) is last
    retained = a.events(k)
    stats = a.statistics(k)
    assert len(retained) == 64
    assert stats.dropped_events == last.seq - 64 == retained[0].seq - 1
    assert stats.skipped_ticks == N - int(mode == "cancel")
    assert sum(e.state.terminal for e in retained) == 1
    assert a.reset(k) is last
    with pytest.raises(StaleCommand):
        a.statistics(k)
    start(a, 2)
    assert stats.event is last and stats.event.duration_ns == 2 * N * T
    assert stats.remaining_budget == 2 * (N - calls)


def test_budget_and_rejected_duration() -> None:
    a = owner(lambda _: pytest.fail("factory before consent"))
    with pytest.raises(ValueError, match="budget"):
        start(a, 1, 2 * N - 1)
    assert a.status is None
    k = start(a, 2)
    assert a.reject(k, 999 * T).duration_ns == 0
    assert a.statistics(k).remaining_budget == 2 * N


def live_events() -> int:
    gc.collect()
    return sum(
        1
        for e in gc.get_objects()
        if type(e) is RunEvent and e.run_id.startswith("stats-memory:")
    )


def test_history_reaches_plateau_and_reset_releases_events() -> None:
    spec = ActionSpec(KEY, (), G, 2)
    a = RunArbiter(
        "stats-memory", ActionRegistry([Registration(spec, lambda _: lambda: None)])
    )
    for n in (1, 2):
        k = start(a, n)
        a.approve(k, 0)
        for i in range(1, N + 1):
            a.poll(k, i * T, grants=G)
            if i in (100, 1000, N):
                assert live_events() == 64
        a.reset(k)
        assert live_events() == 0
