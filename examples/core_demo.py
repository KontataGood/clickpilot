"""Run from the repository root with python -B -S -m examples.core_demo."""

from itertools import groupby

from src.clickpilot.core.actions import ActionKey, ActionPreview, ActionSpec
from src.clickpilot.core.arbiter import RunArbiter
from src.clickpilot.core.lifecycle import RunState
from src.clickpilot.core.registry import ActionRegistry, Handler, Registration

MS = 1_000_000
MARK = ActionKey("demo.mark", 1)
GRANTS = frozenset({"demo.memory"})
SPEC = ActionSpec(MARK, (("label", str),), GRANTS, 1)


def demonstrate(cancel: bool) -> None:
    trace: list[str] = []

    def bind(preview: ActionPreview) -> Handler:
        label = dict(preview.arguments)["label"]
        return lambda: trace.append(str(label))

    owner = RunArbiter("demo", ActionRegistry([Registration(SPEC, bind)]))
    start = owner.start(
        1, [(MARK, {"label": name}) for name in ("A", "B", "C")],
        rounds=1, interval_ms=50, grants=GRANTS, budget=3, now_ns=0,
    )
    key = start.run_id
    plan = [str(dict(step.arguments)["label"]) for step in owner.preview(key)]
    print("\n" + ("Cancel after B" if cancel else "Full run"))
    print(f"{start.state.value} | {MARK.action_id} | {' -> '.join(plan)}")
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
    demonstrate(cancel=False)
    demonstrate(cancel=True)
