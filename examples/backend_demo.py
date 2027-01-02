"""Phase 2 end-to-end rehearsal. Only synthetic inputs and memory records."""

from src.clickpilot.adapters.command_preview import Button, Modifier
from src.clickpilot.adapters.input_guard import Admission, CleanupRequired, GuardError
from src.clickpilot.adapters.input_layout import LayoutRecorder
from src.clickpilot.adapters.preview_session import PreviewSession
from src.clickpilot.adapters.windows_display import Monitor
from src.clickpilot.core.actions import ActionKey, ActionSpec
from src.clickpilot.core.lifecycle import RunState

SCREENS = (Monitor("left", -100, 0, 100, 101, 144), Monitor("main", 0, 0, 101, 101, 96))
KEY = ActionKey("demo.preview", 1)
GRANTS = frozenset({"demo.memory"})
SPEC = ActionSpec(KEY, (), GRANTS, 1)
TICK = 50_000_000

# Independent byte oracle for the selected left display and Ctrl + right.
EXPECTED = {
    bytes(fields.get(i, 0) for i in range(40)): label
    for label, fields in (
        ("move(0,32768)", {13: 128, 20: 1, 21: 192}),
        ("ctrl+", {0: 1, 8: 162}), ("right+", {20: 8}),
        ("right-", {20: 16}), ("ctrl-", {0: 1, 8: 162, 12: 2}),
    )
}


def require(ok: bool) -> None:
    if not ok:
        raise RuntimeError("Unexpected dry-run trace")


def demonstrate(case: str, expected: RunState | None, wanted: str) -> None:
    log: list[str] = []
    held: set[str] = set()

    def sink(image: bytes) -> int:
        label = EXPECTED[image]
        if (case, label) in {("partial", "right+"), ("cleanup error", "right-")}:
            log.append("!" + label)
            return 0
        log.append(label)
        if label.endswith("+"):
            require(label[:-1] not in held)
            held.add(label[:-1])
        elif label.endswith("-"):
            held.remove(label[:-1])
        if case == "cancel" and label == "right+":
            session.close(TICK)
        return 1

    recorder = LayoutRecorder(sink)
    state = Admission(emergency_registered=case != "denied", permitted=True, unlocked=True,
                      focused=True, geometry_current=True, available=True)
    session = PreviewSession(
        "demo", SPEC,
        snapshot=SCREENS, current=lambda: SCREENS, monitor="left", x=0, y=50,
        button=Button.RIGHT, modifiers=(Modifier.LEFT_CTRL,), check=lambda _: state,
        recorder=recorder,
    )
    owner = session.owner
    options = dict(rounds=2, interval_ms=50, grants=GRANTS, budget=2)
    steps = [(KEY, {})]
    plan = owner.preflight(steps, **options)
    try:
        rid = owner.start(1, steps, now_ns=0, expected_plan=plan, **options).run_id
    except GuardError:
        require(case == "denied" and expected is None and owner.status is None)
        require(not log and not held and not recorder.confirmed)
        print("denied        | refused before consent | confirmed=0/0 | held=0")
        return
    require(not log and owner.plan_preview(rid) == plan)
    owner.approve(rid, 0)
    for tick in (1, 2, 3):
        end = owner.poll(rid, tick * TICK, grants=GRANTS)
    require(end.state is expected and [e for e in owner.events(rid) if e.state.terminal] == [end])
    require(recorder.blocked == (case == "cleanup error"))
    if recorder.blocked:
        owner.reset(rid)
        try:
            owner.start(2, steps, now_ns=4 * TICK, expected_plan=plan, **options)
        except CleanupRequired:
            require(owner.status is None)
        else:
            raise RuntimeError("Unsafe restart")
    require(" ".join(log) == wanted and recorder.confirmed == len(log) - wanted.count("!"))
    require(held == ({"right"} if recorder.blocked else set()))
    print(f"{case:13} | {end.state.value:9} | confirmed={recorder.confirmed}/{len(log)} "
          f"| held={len(held)} | recovery={recorder.blocked}")
    print("  " + wanted)
    if recorder.blocked:
        print("  Recovery required: new plan blocked before consent")


if __name__ == "__main__":
    print("ClickPilot | Phase 2 | SIMULATION ONLY | virtual clock | memory, no devices")
    print("Two ticks | left display (-100,50) | 40-byte x64 records | ! = refused")
    full = "move(0,32768) ctrl+ right+ right- ctrl-"
    demonstrate("success", RunState.COMPLETED, full + " " + full)
    demonstrate("denied", None, "")
    demonstrate("cancel", RunState.CANCELLED, full)
    demonstrate("partial", RunState.FAILED, "move(0,32768) ctrl+ !right+ ctrl-")
    demonstrate("cleanup error", RunState.FAILED, "move(0,32768) ctrl+ right+ !right- ctrl-")
    print("PASS | 5 expected outcomes | F08/F12/F13 unverified")
