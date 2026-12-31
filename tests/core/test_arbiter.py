import pytest

from clickpilot.core.actions import ActionKey, ActionPreview, ActionSpec
from clickpilot.core.arbiter import Busy, RunArbiter, StaleCommand
from clickpilot.core.lifecycle import RunState as S
from clickpilot.core.registry import ActionRegistry, Factory, Handler, Registration

T = 50_000_000
G = frozenset({"trace.local"})
KEY = ActionKey("test.trace", 1)
SPEC = ActionSpec(KEY, (), G, 1)


def owner(factory: Factory) -> RunArbiter:
    return RunArbiter("session", ActionRegistry([Registration(SPEC, factory)]))


def start(a: RunArbiter, n: int, rounds: int = 1) -> str:
    return a.start(
        n, [(KEY, {})], rounds=rounds, interval_ms=50, grants=G, budget=2, now_ns=0
    ).run_id


def release(a: RunArbiter, key: str, expected: S) -> None:
    last = a.cancel(key, 0)
    assert last.state is expected
    assert a.poll(key, 10 * T, grants=G) is last
    assert [e for e in a.events(key) if e.state.terminal] == [last]
    assert a.reset(key) is last
    assert a.status is None
    with pytest.raises(StaleCommand):
        a.reset(key)


def test_busy_and_replay_across_reset() -> None:
    calls: list[int] = []
    a = owner(lambda _: lambda: calls.append(1))
    old = start(a, 1)
    assert a.preview(old)[0].spec == SPEC
    with pytest.raises(Busy):
        start(a, 2)
    with pytest.raises(Busy):
        a.reset(old)
    release(a, old, S.REJECTED)
    for n in (1, 2):
        with pytest.raises(StaleCommand):
            start(a, n)
    current = start(a, 3)
    before = a.events(current)
    for stale in (old, "other:3", "session:4"):
        with pytest.raises(StaleCommand):
            a.approve(stale, 0)
        with pytest.raises(StaleCommand):
            a.reject(stale, 0)
    assert a.events(current) == before
    a.approve(current, 0)
    with pytest.raises(ValueError, match="Invalid transition"):
        a.approve(current, 1)
    with pytest.raises(Busy):
        start(a, 4)
    with pytest.raises(StaleCommand):
        a.cancel(old, T)
    with pytest.raises(StaleCommand):
        a.poll(old, T, grants=frozenset())
    assert a.poll(current, T, grants=G).state is S.COMPLETED
    with pytest.raises(StaleCommand):
        a.reset(old)
    with pytest.raises(Busy):
        start(a, 5)
    release(a, current, S.COMPLETED)
    assert calls == [1]


@pytest.mark.parametrize("prepare", [True, False])
def test_stop_during_callback(prepare: bool) -> None:
    calls: list[int] = []

    def stop() -> None:
        event = a.cancel(key, 0)
        assert event.state is (S.CANCELLED if prepare else S.STOPPING)
        assert a.cancel(key, T) is event
        with pytest.raises(Busy):
            a.reset(key)
        with pytest.raises(Busy):
            start(a, 2)
        assert a.poll(key, 2 * T, grants=G) is event
        calls.append(0)

    def factory(_: ActionPreview) -> Handler:
        if prepare:
            stop()

        def handle() -> None:
            calls.append(1)
            stop()

        return handle

    a = owner(factory)
    key = start(a, 1, 2)
    a.approve(key, 0)
    assert a.poll(key, T, grants=G).attempts == int(not prepare)
    release(a, key, S.CANCELLED)
    assert calls == ([0] if prepare else [1, 0])
    assert start(a, 3) != key


def test_validation_and_handler_failure_release() -> None:
    def fail() -> None:
        raise ValueError

    a = owner(lambda _: fail)
    with pytest.raises(ValueError):
        start(a, 1, 0)
    assert a.status is None
    with pytest.raises(StaleCommand):
        start(a, 1)
    key = start(a, 2)
    a.approve(key, 0)
    assert a.poll(key, T, grants=G).errors == 1
    release(a, key, S.FAILED)
    fresh = start(a, 3)
    assert a.reject(fresh, 1, expired=True).attempts == 0
    release(a, fresh, S.REJECTED)


def test_nested_start_during_validation_and_revocation() -> None:
    from collections.abc import Iterator

    from clickpilot.core.playback import Step

    class Nested(list[Step]):
        def __iter__(self) -> Iterator[Step]:
            with pytest.raises(Busy):
                start(a, 2)
            return super().__iter__()

    def factory(_: ActionPreview) -> Handler:
        a.poll(key, T, grants=frozenset())
        return lambda: pytest.fail("dispatch after revocation")

    a = owner(factory)
    key = a.start(
        1, Nested([(KEY, {})]), rounds=1, interval_ms=50, grants=G, budget=1, now_ns=0
    ).run_id
    a.approve(key, 0)
    assert a.poll(key, T, grants=G).attempts == 0
    release(a, key, S.CANCELLED)


@pytest.mark.parametrize("mode", ["factory", "revoke", "waiting"])
def test_late_stop_keeps_last_accepted_poll_time(mode: str) -> None:
    calls: list[int] = []

    def factory(_: ActionPreview) -> Handler:
        if mode == "revoke":
            a.poll(key, 0, grants=frozenset())
        else:
            a.cancel(key, 0)
        return lambda: calls.append(1)

    a = owner(factory)
    key = start(a, 1)
    a.approve(key, T)
    elapsed = T // 2 if mode == "waiting" else 3 * T + 1
    event = a.poll(key, T + elapsed, grants=G)
    if mode == "waiting":
        assert event.state is S.RUNNING
        event = a.cancel(key, 0)
    assert event.state is S.CANCELLED
    assert event.duration_ns == elapsed
    assert [e.at_ns for e in a.events(key)[-2:]] == [T + elapsed] * 2
    assert a.statistics(key).skipped_ticks == (0 if mode == "waiting" else 2)
    assert event.attempts == 0 and not calls
    release(a, key, S.CANCELLED)


def test_preflight_prices_all_rounds_without_reserving_a_run() -> None:
    extra = ActionKey("test.note", 1)
    spec = ActionSpec(extra, (("text", str),), frozenset({"note"}), 3)
    grants = G | spec.requires
    created: list[ActionPreview] = []

    def factory(step: ActionPreview) -> Handler:
        created.append(step)
        return lambda: None

    a = RunArbiter("s", ActionRegistry([
        Registration(SPEC, factory), Registration(spec, factory)
    ]))
    args = {"text": "before"}
    rounds = 10**12
    plan = a.preflight(
        [(KEY, {}), (extra, args)], rounds=rounds, interval_ms=50,
        grants=grants, budget=4 * rounds + 1,
    )
    args["text"] = "after"
    assert plan.steps[1].arguments == (("text", "before"),)
    assert len(plan.steps) == 2 and plan.rounds == rounds
    assert plan.max_actions == 2 * rounds and plan.max_cost == 4 * rounds
    assert plan.required == grants and plan.interval_ms == 50
    assert a.status is None and not created

    # A prior preview does not authorize a later start with fewer grants.
    with pytest.raises(PermissionError):
        a.start(1, [(KEY, {}), (extra, args)], rounds=rounds, interval_ms=50,
                grants=G, budget=4 * rounds, now_ns=0)
    assert a.status is None and not created


def test_preflight_does_not_change_active_run_or_consume_start_numbers() -> None:
    a = owner(lambda _: pytest.fail("unexpected bind"))
    key = start(a, 1)
    a.approve(key, 0)
    before = a.events(key), a.statistics(key)
    for rounds, interval, budget in ((2, 50, 3), (1, 0, 2), (0, 50, 2)):
        with pytest.raises(ValueError):
            a.preflight([(KEY, {}), (KEY, {})], rounds=rounds,
                        interval_ms=interval, grants=G, budget=budget)
    plan = a.preflight([(KEY, {})], rounds=2, interval_ms=50, grants=G, budget=2)
    assert plan.max_cost == 2
    assert before == (a.events(key), a.statistics(key))
    release(a, key, S.CANCELLED)
    assert start(a, 2) == "session:2"


@pytest.mark.parametrize("change", ["rounds", "interval", "budget", "version", "catalog"])
def test_start_compares_full_estimate_before_reserving_slot(change: str) -> None:
    second = ActionKey(KEY.action_id, 2)
    spec = ActionSpec(second, (), G, 1)

    def factory(_: ActionPreview) -> Handler:
        pytest.fail("preflight must not bind")

    def make() -> RunArbiter:
        registry = ActionRegistry([Registration(SPEC, factory), Registration(spec, factory)])
        return RunArbiter("demo", registry)

    a = make()
    plan = a.preflight([(KEY, {})], rounds=1, interval_ms=1000, grants=G, budget=10)
    if change == "catalog":
        a = make()
    with pytest.raises(ValueError, match="Plan changed"):
        a.start(
            1, [(second if change == "version" else KEY, {})],
            rounds=10 if change == "rounds" else 1,
            interval_ms=1 if change == "interval" else 1000,
            grants=G, budget=11 if change == "budget" else 10,
            now_ns=0, expected_plan=plan,
        )
    assert a.status is None
    with pytest.raises(StaleCommand):
        start(a, 1)
    assert start(a, 2) == "demo:2"


def test_matching_estimate_never_supplies_consent_or_live_permissions() -> None:
    a = owner(lambda _: pytest.fail("no live permission"))
    plan = a.preflight([(KEY, {})], rounds=2, interval_ms=50, grants=G, budget=3)
    event = a.start(
        1, [(KEY, {})], rounds=2, interval_ms=50, grants=G, budget=3,
        now_ns=0, expected_plan=plan,
    )
    key = event.run_id
    assert a.plan_preview(key) == plan and a.plan_preview(key) is not plan
    assert a.preview(key) == plan.steps and plan.budget == 3
    assert event.state is S.AWAITING_CONSENT
    assert a.poll(key, T, grants=G) is event
    a.approve(key, T)
    assert a.poll(key, 2 * T, grants=frozenset()).state is S.CANCELLED
    assert a.statistics(key).remaining_budget == 3
    release(a, key, S.CANCELLED)
    with pytest.raises(StaleCommand):
        a.plan_preview(key)


def test_mutated_inputs_and_busy_slot_with_expected_plan() -> None:
    spec = ActionSpec(KEY, (("label", str),), G, 1)

    def factory(_: ActionPreview) -> Handler:
        pytest.fail("must not bind")

    a = RunArbiter("s", ActionRegistry([Registration(spec, factory)]))
    args = {"label": "before"}
    plan = a.preflight([(KEY, args)], rounds=1, interval_ms=50, grants=G, budget=1)

    def request(number: int, grants: frozenset[str]) -> str:
        return a.start(
            number, [(KEY, args)], rounds=1, interval_ms=50, grants=grants,
            budget=1, now_ns=0, expected_plan=plan,
        ).run_id

    args["label"] = "changed"
    with pytest.raises(ValueError, match="Plan changed"):
        request(1, G)
    args["label"] = "before"
    with pytest.raises(PermissionError):
        request(2, frozenset())
    key = request(3, G)
    args.clear()
    with pytest.raises(Busy):
        request(4, G)
    assert a.plan_preview(key) == plan
    release(a, key, S.REJECTED)


class ReloadableCatalog(ActionRegistry):

    def replace(self, factory: Factory) -> None:
        # Simulate a catalog reload without changing key, cost or permissions.
        super().__init__([Registration(SPEC, factory)])


@pytest.mark.parametrize("when", ["before", "during", "cancel"])
def test_generation_change_closes_dispatch_gate(when: str) -> None:
    calls: list[str] = []

    def replacement(_: ActionPreview) -> Handler:
        calls.append("new factory")
        return lambda: calls.append("new handler")

    def original(_: ActionPreview) -> Handler:
        catalog.replace(replacement)
        if when == "cancel":
            a.cancel(key, T)
        return lambda: calls.append("old handler")

    catalog = ReloadableCatalog([Registration(SPEC, original)])
    a = RunArbiter("demo", catalog)
    plan = a.preflight([(KEY, {})], rounds=1, interval_ms=50, grants=G, budget=1)
    key = a.start(
        1, [(KEY, {})], rounds=1, interval_ms=50, grants=G, budget=1,
        now_ns=0, expected_plan=plan,
    ).run_id
    a.approve(key, 0)
    if when == "before":
        catalog.replace(replacement)
    event = a.poll(key, T, grants=G)
    assert calls == []
    assert event.attempts == 0 and a.statistics(key).remaining_budget == 1
    release(a, key, S.CANCELLED if when == "cancel" else S.FAILED)
    assert start(a, 2) == "demo:2"


def test_generation_change_during_argument_snapshot_rejects_plan() -> None:
    from collections import UserDict
    from collections.abc import Iterator

    catalog = ReloadableCatalog([Registration(SPEC, lambda _: lambda: None)])

    class ReloadingArgs(UserDict[str, str]):
        def __iter__(self) -> Iterator[str]:
            catalog.replace(lambda _: lambda: None)
            return super().__iter__()

    a = RunArbiter("demo", catalog)
    with pytest.raises(ValueError, match="Catalog changed"):
        a.start(
            1, [(KEY, ReloadingArgs())], rounds=1, interval_ms=50,
            grants=G, budget=1, now_ns=0,
        )
    assert a.status is None
    assert start(a, 2) == "demo:2"


@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("outcome", ["revoke", "revoke_and_replace", "error"])
def test_catalog_read_during_admission(when: str, outcome: str) -> None:
    calls: list[str] = []

    class CallbackRegistry(ActionRegistry):
        armed = False

        @property
        def generation(self) -> object:
            if self.armed:
                self.armed = False
                if outcome == "error":
                    raise RuntimeError("private")
                a.poll(key, T + 1, grants=frozenset())
                if outcome == "revoke_and_replace":
                    return object()
            return super().generation

    def factory(_: ActionPreview) -> Handler:
        calls.append("bind")
        registry.armed = when == "after"
        return lambda: calls.append("dispatch")

    registry = CallbackRegistry([Registration(SPEC, factory)])
    a = RunArbiter("demo", registry)
    key = start(a, 1)
    a.approve(key, 0)
    registry.armed = when == "before"
    event = a.poll(key, T, grants=G)
    assert calls == ([] if when == "before" else ["bind"])
    assert event.attempts == 0 and a.statistics(key).remaining_budget == 2
    assert event.errors == int(outcome == "error")
    assert "private" not in repr(a.events(key))
    release(a, key, S.FAILED if outcome == "error" else S.CANCELLED)
