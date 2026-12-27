from dataclasses import FrozenInstanceError, replace
from typing import Any

import pytest

from clickpilot.core.actions import ActionKey, ActionPreview, ActionSpec, Scalar
from clickpilot.core.registry import ActionRegistry, Handler, Registration

KEY = ActionKey("test.trace", 1)
GRANTS = frozenset({"trace.write", "trace.local"})
SPEC = ActionSpec(KEY, (("point", str), ("sequence", int)), GRANTS, 2)


class Trace:
    def __init__(self) -> None:
        self.created = 0
        self.events: list[ActionPreview] = []

    def factory(self, preview: ActionPreview) -> Handler:
        self.created += 1
        return lambda: self.events.append(preview)


def test_snapshot_and_lazy_binding() -> None:
    trace = Trace()
    catalog = ActionRegistry([Registration(SPEC, trace.factory)])
    args: dict[str, Scalar] = {"sequence": 1, "point": "a"}
    preview = catalog.preview(KEY, args, grants=GRANTS, budget=2)
    assert preview.arguments == (("point", "a"), ("sequence", 1))
    assert trace.created == 0
    handler = catalog.bind(KEY, args, grants=GRANTS, budget=2)
    args["point"] = "b"
    assert trace.created == 1 and not trace.events
    handler()
    assert trace.events == [preview]
    with pytest.raises(FrozenInstanceError):
        setattr(preview.spec, "cost", 0)


def test_exact_version_and_duplicate_registration() -> None:
    trace = Trace()
    entry = Registration(SPEC, trace.factory)
    with pytest.raises(ValueError, match="Duplicate"):
        ActionRegistry([entry, entry])
    v2 = replace(SPEC, key=ActionKey(KEY.action_id, 2), cost=3)
    entries = [entry, Registration(v2, trace.factory)]
    catalog = ActionRegistry(entries)
    entries.clear()
    assert catalog.describe(KEY) == SPEC
    assert catalog.describe(v2.key) == v2
    for key in (ActionKey(KEY.action_id, 3), ActionKey("missing", 1)):
        with pytest.raises(KeyError):
            catalog.bind(key, {}, grants=GRANTS, budget=5)
    assert trace.created == 0


@pytest.mark.parametrize(
    "args",
    [
        {"point": "a"},
        {"point": "a", "sequence": 1, "extra": 1},
        {"point": "a", "sequence": True},
        {"point": 1, "sequence": 2},
    ],
)
def test_schema_fails_before_factory(args: dict[str, Scalar]) -> None:
    trace = Trace()
    catalog = ActionRegistry([Registration(SPEC, trace.factory)])
    with pytest.raises((TypeError, ValueError)):
        catalog.bind(KEY, args, grants=GRANTS, budget=2)
    assert trace.created == 0


def test_preview_does_not_authorize_binding() -> None:
    trace = Trace()
    catalog = ActionRegistry([Registration(SPEC, trace.factory)])
    args: dict[str, Scalar] = {"sequence": 1, "point": "a"}
    catalog.preview(KEY, args, grants=GRANTS, budget=2)
    with pytest.raises(PermissionError):
        catalog.bind(KEY, args, grants=frozenset({"trace.local"}), budget=2)
    with pytest.raises(ValueError, match="budget"):
        catalog.bind(KEY, args, grants=GRANTS, budget=1)
    assert trace.created == 0


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, "1"])
def test_strict_positive_numbers(bad: Any) -> None:
    with pytest.raises(ValueError):
        ActionKey("trace", bad)
    with pytest.raises(ValueError):
        replace(SPEC, cost=bad)


def test_invalid_specs() -> None:
    with pytest.raises(ValueError):
        ActionKey(" ", 1)
    with pytest.raises(ValueError):
        replace(SPEC, fields=(("n", int), ("n", str)))
    with pytest.raises(ValueError):
        replace(SPEC, requires=frozenset({""}))


def test_delayed_poll_never_replays_missed_actions() -> None:
    from clickpilot.core.schedule import PeriodicSchedule

    trace = Trace()
    catalog = ActionRegistry([Registration(SPEC, trace.factory)])
    schedule = PeriodicSchedule(start_ns=0, interval_ms=50)
    for now_ms in (0, 49, 50, 50, 213, 213, 250):
        tick = schedule.poll(now_ms * 1_000_000)
        if tick is not None:
            handler = catalog.bind(
                KEY,
                {"point": "a", "sequence": tick.due_ns // 50_000_000},
                grants=GRANTS,
                budget=2,
            )
            handler()
    assert [dict(event.arguments)["sequence"] for event in trace.events] == [1, 4, 5]
