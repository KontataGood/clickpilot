"""No Qt, input libraries or desktop. Run with unittest discover."""

from dataclasses import replace
from unittest import TestCase

from clickpilot.adapters.windows_display import Monitor, project
from clickpilot.core.actions import ActionKey, ActionSpec
from clickpilot.core.arbiter import RunArbiter
from clickpilot.core.lifecycle import RunState
from clickpilot.core.registry import ActionRegistry, Registration

LEFT = Monitor("left", -100, 0, 100, 101, 144)
MAIN = Monitor("main", 0, 0, 101, 101, 96)
PAIR = (LEFT, MAIN)


class DisplayTests(TestCase):
    def test_signed_desktop_and_vertical(self):
        top = Monitor("top", 0, -100, 101, 100, 192)
        for layout, first in ((PAIR, LEFT), ((top, MAIN), top)):
            with self.subTest(layout=layout):
                self.assertEqual(project(layout, lambda: layout, first.name, 0, 0), (0, 0))
                self.assertEqual(project(layout, lambda: layout, "main", 100, 100), (65535, 65535))
        self.assertEqual(project(PAIR, lambda: PAIR, "main", 0, 50), (32768, 32768))
        for dpi in (96, 144, 192):
            single = (replace(MAIN, dpi=dpi),)
            self.assertEqual(project(single, lambda: single, "main", 50, 50), (32768, 32768))

    def test_invalid_geometry(self):
        for layout, x, y in (((), 0, 0), ((MAIN, MAIN), 0, 0), ((replace(MAIN, width=1),), 0, 0),
                             (PAIR, True, 0), (PAIR, -1, 0), (PAIR, 0, 101), ((LEFT,), 0, 0)):
            with self.subTest(layout=layout, x=x, y=y), self.assertRaises(ValueError):
                project(layout, lambda: layout, "main", x, y)

    def test_arbiter_stops_before_second_preview(self):
        key = ActionKey("test.preview", 1)
        grants = frozenset({"trace.local"})
        spec = ActionSpec(key, (), grants, 1)
        for case in ("cancel", "unplug", "dpi", "error", "ok"):
            with self.subTest(case=case):
                trace = []
                reads = []

                def current():
                    reads.append(1)
                    if len(reads) == 2:
                        if case == "error":
                            raise OSError("unavailable")
                        if case == "unplug":
                            return (MAIN,)
                        if case == "dpi":
                            return LEFT, replace(MAIN, dpi=144)
                    return PAIR

                def bind(_):
                    return lambda: trace.append(project(PAIR, current, "main", 0, 50))

                owner = RunArbiter("test", ActionRegistry([Registration(spec, bind)]))
                steps = [(key, {})]
                options = dict(rounds=2, interval_ms=50, grants=grants, budget=2)
                plan = owner.preflight(steps, **options)
                rid = owner.start(1, steps, expected_plan=plan, now_ns=0, **options).run_id
                self.assertFalse(reads)
                owner.approve(rid, 0)
                owner.poll(rid, 50_000_000, grants=grants)
                if case == "cancel":
                    owner.cancel(rid, 75_000_000)
                end = owner.poll(rid, 100_000_000, grants=grants)
                self.assertIs(owner.poll(rid, 150_000_000, grants=grants), end)
                expected = {"cancel": RunState.CANCELLED, "ok": RunState.COMPLETED}
                self.assertIs(end.state, expected.get(case, RunState.FAILED))
                self.assertEqual(trace, [(32768, 32768)] * (2 if case == "ok" else 1))
                self.assertEqual(len(reads), 1 if case == "cancel" else 2)
                self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
