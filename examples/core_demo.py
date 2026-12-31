"""Run from the repository root with python -B -S -m examples.core_demo."""

from itertools import groupby

from src.clickpilot.core.actions import ActionKey, ActionPreview, ActionSpec
from src.clickpilot.core.arbiter import RunArbiter
from src.clickpilot.core.lifecycle import RunState
from src.clickpilot.core.playback import Step
from src.clickpilot.core.registry import ActionRegistry, Handler, Registration

MS = 1_000_000
MARK = ActionKey("demo.mark", 1)
GRANTS = frozenset({"demo.memory"})
SPEC = ActionSpec(MARK, (("label", str),), GRANTS, 1)


def demonstrate(*, cancel: bool = False, changed: bool = False) -> None:
    trace: list[str] = []
    bindings = 0

    def bind(preview: ActionPreview) -> Handler:
        nonlocal bindings
        bindings += 1
        label = dict(preview.arguments)["label"]
        return lambda: trace.append(str(label))

    owner = RunArbiter("demo", ActionRegistry([Registration(SPEC, bind)]))
    steps: list[Step] = [(MARK, {"label": name}) for name in ("A", "B", "C")]
    estimate = owner.preflight(steps, rounds=1, interval_ms=50, grants=GRANTS, budget=3)
    title = "Cancel after B" if cancel else "Full run"
    print("\n" + ("Changed interval" if changed else title))
    print(
        f"Preflight | actions={estimate.max_actions} cost={estimate.max_cost} "
        f"budget={estimate.budget} interval_ms={estimate.interval_ms} "
        f"requires={','.join(sorted(estimate.required))}"
    )
    if owner.status is not None or bindings or trace:
        raise RuntimeError("Preflight had side effects")

    interval = 10 if changed else 50
    try:
        start = owner.start(
            1, steps, rounds=1, interval_ms=interval, grants=GRANTS, budget=3,
            now_ns=0, expected_plan=estimate,
        )
    except ValueError as exc:
        if not changed or str(exc) != "Plan changed since preflight":
            raise
        if owner.status is not None or bindings or trace:
            raise RuntimeError("Changed plan had side effects") from exc
        print(f"REFUSED | interval_ms={interval} | bindings={bindings} actions={len(trace)}")
        return

    key = start.run_id
    actual = owner.plan_preview(key)
    if changed or actual != estimate or start.state is not RunState.AWAITING_CONSENT:
        raise RuntimeError("Unexpected plan or consent state")
    plan = [str(dict(step.arguments)["label"]) for step in actual.steps]
    print(f"Plan matched | {start.state.value} | {MARK.action_id} | {' -> '.join(plan)}")
    owner.approve(key, 0)
    for ms in (50, 150, 200):
        if cancel and ms == 200:
            owner.cancel(key, 175 * MS)
            print("175 ms | cancel requested")
        event = owner.poll(key, ms * MS, grants=GRANTS)
        print(f"{ms:3} ms | {event.state.value:9} | {' '.join(trace)}")

    stats = owner.statistics(key)
    end = stats.event
    states = (event.state.value for event in owner.events(key))
    print(" -> ".join(state for state, _ in groupby(states)))
    print(
        f"recorded={end.succeeded}/3 errors={end.errors} "
        f"skipped_ticks={stats.skipped_ticks} budget_left={stats.remaining_budget} "
        f"duration_ms={end.duration_ns // MS}"
    )
    expected = ["A", "B"] if cancel else ["A", "B", "C"]
    if (
        trace != expected
        or end.state is not (RunState.CANCELLED if cancel else RunState.COMPLETED)
        or end.succeeded != len(expected)
        or end.attempts != len(expected)
        or end.errors
        or stats.skipped_ticks != 1
        or stats.remaining_budget != 3 - len(expected)
        or end.duration_ns != (175 if cancel else 200) * MS
    ):
        raise RuntimeError("Unexpected virtual trace")


if __name__ == "__main__":
    print("ClickPilot Core | DEMO ONLY | virtual time | memory only")
    demonstrate(changed=True)
    demonstrate()
    demonstrate(cancel=True)
