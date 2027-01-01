import subprocess
import sys
from pathlib import Path
from dataclasses import replace
from unittest import TestCase

from clickpilot.adapters.command_preview import Button, CommandPreview, Edge, Modifier, Move
from clickpilot.adapters.input_guard import Admission, CleanupRequired, GuardError
from clickpilot.adapters.windows_display import Monitor
from clickpilot.core.actions import ActionKey, ActionSpec
from clickpilot.core.arbiter import RunArbiter
from clickpilot.core.lifecycle import RunState
from clickpilot.core.registry import ActionRegistry, Registration

READY = Admission(emergency_registered=True, permitted=True, unlocked=True,
                  focused=True, geometry_current=True, available=True)
SCREENS = (Monitor("aux", -100, 0, 100, 101, 144), Monitor("main", 0, 0, 101, 101, 96))
CTRL, SHIFT = Modifier.LEFT_CTRL, Modifier.LEFT_SHIFT
POINT = Move(0, 32768)


class PreviewTests(TestCase):
    def setUp(self):
        self.trace = []

    def make(self, **kwargs):
        options = dict(snapshot=SCREENS, current=lambda: SCREENS, monitor="aux", x=0, y=50,
                       button=Button.LEFT, modifiers=(), check=lambda _: READY,
                       record=lambda cmd: self.trace.append(cmd) or 1)
        return CommandPreview(**(options | kwargs))

    def test_native_fields_and_release_order(self):
        for button, flags in ((Button.LEFT, [2, 4]), (Button.RIGHT, [8, 16])):
            self.trace.clear()
            self.make(button=button, modifiers=(CTRL, SHIFT)).perform()
            self.assertEqual(self.trace, [POINT, Edge(CTRL, True), Edge(SHIFT, True),
                                          Edge(button, True), Edge(button, False),
                                          Edge(SHIFT, False), Edge(CTRL, False)])
            self.assertEqual([cmd.flags for cmd in self.trace], [0xC001, 0, 0, *flags, 2, 2])
            self.assertEqual([cmd.control.value for cmd in self.trace[1:3]], [0xA2, 0xA0])

    def test_bad_data_before_record(self):
        for options in ({"modifiers": (CTRL, CTRL)}, {"x": 100}, {"button": "left"},
                        {"modifiers": (1,)}, {"current": lambda: ()}):
            with self.assertRaises(ValueError):
                self.make(**options).perform()
        for factory in (lambda: Move(65536, 0), lambda: Move(False, 0),
                        lambda: Edge(2, True), lambda: Edge(CTRL, 1)):
            with self.assertRaises(ValueError):
                factory()
        self.assertEqual(self.trace, [])

    def test_layout_change_or_refusal_after_modifier(self):
        for reason in ("dpi", "permission", "zero", "unknown", "error"):
            self.trace.clear()

            def current():
                if len(self.trace) == 2 and reason == "dpi":
                    return replace(SCREENS[0], dpi=192), SCREENS[1]
                return SCREENS

            def check(name):
                return replace(READY, permitted=not (name == "LEFT" and reason == "permission"))

            def record(cmd):
                if cmd == Edge(Button.LEFT, True):
                    if reason == "error":
                        raise OSError
                    return 0 if reason == "zero" else 2
                self.trace.append(cmd)
                return 1

            preview = self.make(modifiers=(CTRL,), current=current, check=check, record=record)
            with self.assertRaises((GuardError, OSError, ValueError)):
                preview.perform()
            self.assertEqual(preview.blocked, reason in ("error", "unknown"))
            with self.assertRaises(GuardError):
                preview.perform()
            self.assertEqual(self.trace, [POINT, Edge(CTRL, True), Edge(CTRL, False)])

    def test_cleanup_failure_does_not_skip_key_release(self):
        def record(cmd):
            self.trace.append(cmd)
            return int(cmd != Edge(Button.LEFT, False))

        preview = self.make(modifiers=(CTRL,), record=record)
        for _ in range(2):
            with self.assertRaises(CleanupRequired):
                preview.perform()
        self.assertTrue(preview.blocked)
        self.assertEqual(self.trace[-1], Edge(CTRL, False))
        self.assertEqual(len(self.trace), 5)

    def test_arbiter_stop_at_each_boundary(self):
        for after in (1, 2, 3, None):
            self.trace.clear()

            def record(cmd):
                self.trace.append(cmd)
                if len(self.trace) == after:
                    preview.stop()
                    owner.cancel(rid, 50_000_000)
                return 1

            preview = self.make(modifiers=(CTRL,), record=record)
            key = ActionKey("test.preview", 1)
            grants = frozenset({"trace.local"})
            entry = Registration(ActionSpec(key, (), grants, 1), lambda _: preview.perform)
            owner = RunArbiter("test", ActionRegistry([entry]))
            options = dict(rounds=1, interval_ms=50, grants=grants, budget=1)
            steps = [(key, {})]
            plan = owner.preflight(steps, **options)
            rid = owner.start(1, steps, expected_plan=plan, now_ns=0, **options).run_id
            self.assertFalse(self.trace)
            owner.approve(rid, 0)
            end = owner.poll(rid, 50_000_000, grants=grants)
            state = {None: RunState.COMPLETED, 3: RunState.CANCELLED}.get(after, RunState.FAILED)
            self.assertIs(end.state, state)
            self.assertIs(owner.poll(rid, 100_000_000, grants=grants), end)
            self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
            controls = [CTRL, Button.LEFT][:(after or 3) - 1]
            self.assertEqual(self.trace, [POINT] + [Edge(c, True) for c in controls]
                             + [Edge(c, False) for c in reversed(controls)])

    def test_no_desktop_modules(self):
        subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-c",
             "import sys; sys.path.insert(0, 'src'); import clickpilot.adapters.command_preview; "
             "assert {'PySide6','pyautogui','pynput','win32api','ctypes'}.isdisjoint(sys.modules)"],
            cwd=Path(__file__).resolve().parents[1], timeout=10, check=True,
        )

    def test_denied_or_unconfirmed_move_never_reaches_button(self):
        for reply in (0, None):
            self.trace.clear()

            def record(cmd):
                self.trace.append(cmd)
                return reply

            preview = self.make(record=record)
            with self.assertRaises(GuardError):
                preview.perform()
            self.assertEqual(self.trace, [POINT])
        self.trace.clear()
        denied = self.make(check=lambda _: replace(READY, emergency_registered=False))
        with self.assertRaises(GuardError):
            denied.perform()
        self.assertFalse(self.trace)
