from asyncio import CancelledError

import pytest

from clickpilot.core.actions import ActionKey, ActionPreview, ActionSpec, Scalar
from clickpilot.core.lifecycle import RunState as S
from clickpilot.core.playback import ScheduledRun, Step
from clickpilot.core.registry import ActionRegistry, Factory, Handler, Registration

MS = 1_000_000
GRANTS = frozenset({"trace.local"})
KEY = ActionKey("test.point", 1)
SPEC = ActionSpec(KEY, (("point", str), ("kind", str)), GRANTS, 2)


def build(
    factory: Factory, steps: list[Step], *, rounds: int = 1, budget: int = 12
) -> ScheduledRun:
    return ScheduledRun(
        "r1",
        ActionRegistry([Registration(SPEC, factory)]),
        steps,
        rounds=rounds,
        interval_ms=50,
        grants=GRANTS,
        budget=budget,
        now_ns=0,
    )


def point(name: str, kind: str = "left") -> Step:
    return KEY, {"point": name, "kind": kind}


class Trace:
    def __init__(self) -> None:
        self.created = 0
        self.calls: list[dict[str, Scalar]] = []

    def factory(self, preview: ActionPreview) -> Handler:
        self.created += 1
        return lambda: self.calls.append(dict(preview.arguments))


def test_two_rounds_snapshot_and_no_catch_up() -> None:
    trace = Trace()
    first: dict[str, Scalar] = {"point": "a", "kind": "left"}
    steps = [(KEY, first), point("b", "right"), point("c", "double")]
    playback = build(trace.factory, steps, rounds=2)
    steps.clear()
    first["kind"] = "mutated"
    assert playback.next_ns is None
    assert playback.poll(100 * MS, grants=GRANTS).state is S.AWAITING_CONSENT
    assert (trace.created, trace.calls) == (0, [])
    playback.approve(200 * MS)
    assert playback.next_ns == 250 * MS
    assert playback.poll(249 * MS, grants=GRANTS).attempts == 0
    for now in (250, 250, 413, 413, 450, 500, 550, 600, 1000):
        playback.poll(now * MS, grants=GRANTS)
    assert (
        trace.calls
        == [
            {"point": "a", "kind": "left"},
            {"point": "b", "kind": "right"},
            {"point": "c", "kind": "double"},
        ]
        * 2
    )
    assert trace.created == 6
    assert playback.status.state is S.COMPLETED
    assert playback.status.succeeded == playback.status.attempts == 6
    assert playback.skipped == 2
    assert playback.remaining_budget == 0
    assert playback.next_ns is None
    assert sum(e.state.terminal for e in playback.events) == 1


@pytest.mark.parametrize(
    "steps,rounds,budget",
    [
        ([], 1, 1),
        ([point("a")], 0, 2),
        ([point("a")], True, 2),
        ([point("a"), point("b"), point("c")], 2, 11),
        ([point("a")], 10**18, 10),
        ([point("a"), (KEY, {"kind": "right"})], 1, 4),
        ([point("a"), (ActionKey("test.point", 2), {})], 1, 4),
    ],
)
def test_invalid_whole_plan_never_binds(
    steps: list[Step], rounds: int, budget: int
) -> None:
    trace = Trace()
    with pytest.raises((ValueError, KeyError)):
        build(trace.factory, steps, rounds=rounds, budget=budget)
    assert not trace.created


@pytest.mark.parametrize("explicit", [True, False])
def test_revocation_between_steps_is_final(explicit: bool) -> None:
    trace = Trace()
    playback = build(trace.factory, [point("a"), point("b")])
    playback.approve(0)
    playback.poll(50 * MS, grants=GRANTS)
    if explicit:
        playback.cancel(51 * MS)
    else:
        playback.poll(51 * MS, grants=frozenset())
    assert playback.status.state is S.CANCELLED
    assert playback.next_ns is None
    playback.poll(200 * MS, grants=GRANTS)
    assert trace.created == len(trace.calls) == 1
    assert playback.remaining_budget == 10


@pytest.mark.parametrize("explicit", [True, False])
def test_withdraw_in_factory_prevents_dispatch_and_debit(explicit: bool) -> None:
    calls: list[str] = []

    def factory(preview: ActionPreview) -> Handler:
        if explicit:
            playback.cancel(55 * MS)
        else:
            playback.poll(55 * MS, grants=frozenset())
        return lambda: calls.append("unexpected")

    playback = build(factory, [point("a")])
    playback.approve(0)
    result = playback.poll(50 * MS, grants=GRANTS)
    assert result.state is S.CANCELLED and result.attempts == 0
    assert playback.remaining_budget == 12 and not calls


def test_cancel_during_last_step_wins_over_completion() -> None:
    def handler() -> None:
        playback.poll(200 * MS, grants=GRANTS)
        playback.cancel(55 * MS)

    playback = build(lambda _: handler, [point("a")])
    playback.approve(0)
    result = playback.poll(50 * MS, grants=GRANTS)
    assert result.state is S.CANCELLED and result.succeeded == 1
    assert playback.skipped == 0
    assert sum(e.state.terminal for e in playback.events) == 1


@pytest.mark.parametrize("in_factory", [True, False])
def test_binding_or_dispatch_failure_does_not_retry(in_factory: bool) -> None:
    def fail() -> None:
        raise ValueError("sensitive")

    def factory(preview: ActionPreview) -> Handler:
        if in_factory:
            fail()
        return fail

    playback = build(factory, [point("a")])
    playback.approve(0)
    error = playback.poll(50 * MS, grants=GRANTS)
    assert error.state is S.FAILED and error.errors == 1
    assert error.attempts == int(not in_factory)
    assert playback.remaining_budget == (12 if in_factory else 10)
    assert "sensitive" not in repr(playback.events)
    assert playback.poll(100 * MS, grants=GRANTS) == error


def test_multipoint_statistics_survive_eviction_and_inflight_stop() -> None:
    calls: list[dict[str, Scalar]] = []

    def factory(preview: ActionPreview) -> Handler:
        def handle() -> None:
            calls.append(dict(preview.arguments))
            if len(calls) == 120:
                playback.cancel(6010 * MS)

        return handle

    steps = [point("a"), point("b", "right"), point("c", "double")]
    playback = build(factory, steps, rounds=41, budget=246)
    playback.approve(0)
    for i in range(1, 124):
        playback.poll(i * 50 * MS, grants=GRANTS)
    stats = playback.statistics
    assert calls == [dict(args) for _, args in steps] * 40
    assert stats.event.state is S.CANCELLED
    assert stats.event.attempts == stats.event.succeeded == len(calls)
    assert stats.event.duration_ns == 6010 * MS
    assert stats.remaining_budget == 6 and stats.skipped_ticks == 0
    assert stats.dropped_events > 0


@pytest.mark.parametrize("signal", [KeyboardInterrupt, CancelledError])
@pytest.mark.parametrize("withdraw", [False, True])
def test_interrupted_factory_closes_admission(
    signal: type[BaseException], withdraw: bool
) -> None:
    trace = Trace()
    preparations = 0

    def factory(preview: ActionPreview) -> Handler:
        nonlocal preparations
        preparations += 1
        if preparations == 1:
            if withdraw:
                playback.cancel(55 * MS)
            raise signal("private")
        return trace.factory(preview)

    playback = build(factory, [point("a")])
    playback.approve(0)
    with pytest.raises(signal):
        playback.poll(50 * MS, grants=GRANTS)
    final = playback.status
    assert final.state is (S.CANCELLED if withdraw else S.FAILED)
    assert final.errors == int(not withdraw)
    assert final.attempts == final.succeeded == 0
    assert playback.remaining_budget == 12 and playback.next_ns is None
    assert playback.poll(100 * MS, grants=GRANTS) is final
    assert playback.cancel(101 * MS) is final
    assert preparations == 1 and not trace.calls
    assert sum(e.state.terminal for e in playback.events) == 1
    assert "private" not in repr(playback.events)
