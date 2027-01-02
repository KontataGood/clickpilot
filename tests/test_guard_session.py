from unittest import TestCase

from clickpilot.adapters.command_preview import Button, CommandPreview, Modifier
from clickpilot.adapters.input_guard import Admission, CleanupRequired, GuardError
from clickpilot.adapters.input_layout import LayoutRecorder
from clickpilot.adapters.windows_display import Monitor

SCREEN = (Monitor("main", 0, 0, 101, 101, 96),)
READY = Admission(emergency_registered=True, permitted=True, unlocked=True,
                  focused=True, geometry_current=True, available=True)


class SessionTests(TestCase):
    def setUp(self):
        self.calls = []
        self.recorder = LayoutRecorder(self.sink)
        self.hook = lambda _: 1

    def sink(self, image):
        self.calls.append(image)
        return self.hook(len(self.calls))

    def target(self, x, recorder=None):
        return CommandPreview(snapshot=SCREEN, current=lambda: SCREEN, monitor="main",
                              x=x, y=50, button=Button.RIGHT, modifiers=(Modifier.LEFT_CTRL,),
                              check=lambda _: READY, record=recorder or self.recorder)

    def test_failed_release_rejects_previous_and_new_targets(self):
        first, second = self.target(1), self.target(2)
        self.hook = lambda n: int(n != 4)
        with self.assertRaises(CleanupRequired):
            first.perform()
        for other in (second, self.target(3)):
            with self.assertRaises(CleanupRequired):
                other.perform()
            self.assertTrue(other.blocked)
        self.assertEqual(len(self.calls), 5)
        self.assertEqual(self.recorder.confirmed, 4)

    def test_nested_dispatch_denied_during_acquisition_and_cleanup(self):
        first, second = self.target(1), self.target(2)

        def nested(n):
            if n in (1, 4, 5):
                with self.assertRaises(GuardError):
                    second.perform()
            return 1

        self.hook = nested
        first.perform()
        second.perform()
        self.assertEqual(self.recorder.confirmed, 10)

    def test_stop_from_other_target_unwinds_only_owner(self):
        first, second = self.target(1), self.target(2)

        def stop(n):
            if n == 2:
                second.stop()
            return 1

        self.hook = stop
        with self.assertRaises(GuardError):
            first.perform()
        with self.assertRaises(GuardError):
            self.target(3).perform()
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.calls[-1][12], 2)
        isolated = LayoutRecorder(lambda _: 1)
        self.target(4, isolated).perform()
        self.assertEqual(isolated.confirmed, 5)

    def test_unknown_delivery_latches_across_target_change(self):
        self.hook = lambda n: 2 if n == 3 else 1
        with self.assertRaises(CleanupRequired):
            self.target(1).perform()
        with self.assertRaises(CleanupRequired):
            self.recorder.ensure_open()
        with self.assertRaises(CleanupRequired):
            self.target(2).perform()
        self.assertEqual(len(self.calls), 4)

    def owner(self, check=None):
        from clickpilot.core.actions import ActionKey, ActionSpec
        from clickpilot.core.arbiter import RunArbiter
        from clickpilot.core.registry import ActionRegistry, Registration

        key = ActionKey("test.guard", 1)
        grants = frozenset({"trace.local"})
        self.steps = [(key, {})]
        self.options = dict(rounds=1, interval_ms=50, grants=grants, budget=1)
        spec = ActionSpec(key, (), grants, 1)
        registry = ActionRegistry([Registration(spec, lambda _: self.target(2).perform)])
        return RunArbiter("test", registry, ensure_open=check or self.recorder.ensure_open)

    def fail_cleanup(self):
        self.hook = lambda n: int(n != 4)
        with self.assertRaises(CleanupRequired):
            self.target(1).perform()

    def test_broken_session_cannot_publish_even_with_matching_plan(self):
        from clickpilot.core.arbiter import StaleCommand

        owner = self.owner()
        plan = owner.preflight(self.steps, **self.options)
        self.fail_cleanup()
        with self.assertRaises(CleanupRequired):
            owner.start(1, self.steps, expected_plan=plan, now_ns=0, **self.options)
        self.assertIsNone(owner.status)
        with self.assertRaises(StaleCommand):
            owner.start(1, self.steps, now_ns=0, **self.options)
        self.assertEqual(len(self.calls), 5)

    def test_failure_during_consent_withdraws_once(self):
        from clickpilot.core.lifecycle import RunState

        owner = self.owner()
        rid = owner.start(1, self.steps, now_ns=0, **self.options).run_id
        self.fail_cleanup()
        with self.assertRaises(CleanupRequired):
            owner.approve(rid, 1)
        end = owner.cancel(rid, 2)
        self.assertIs(end.state, RunState.REJECTED)
        self.assertEqual(end.attempts, 0)
        self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
        owner.reset(rid)
        with self.assertRaises(CleanupRequired):
            owner.start(2, self.steps, now_ns=3, **self.options)
        self.assertEqual(len(self.calls), 5)

    def test_reentrant_cancel_wins_and_nested_approval_is_busy(self):
        from clickpilot.core.arbiter import Busy
        from clickpilot.core.lifecycle import RunState

        def check():
            if owner.status is not None:
                with self.assertRaises(Busy):
                    owner.approve(rid, 1)
                owner.cancel(rid, 2)
                with self.assertRaises(Busy):
                    owner.reset(rid)

        owner = self.owner(check)
        rid = owner.start(1, self.steps, now_ns=0, **self.options).run_id
        end = owner.approve(rid, 1)
        self.assertIs(end.state, RunState.REJECTED)
        self.assertIs(owner.reset(rid), end)
        self.assertFalse(self.calls)

    def test_cancel_while_waiting_does_not_need_open_session(self):
        owner = self.owner()
        rid = owner.start(1, self.steps, now_ns=0, **self.options).run_id
        self.recorder.stop()
        end = owner.cancel(rid, 1)
        self.assertIs(owner.reset(rid), end)
        with self.assertRaises(GuardError):
            owner.start(2, self.steps, now_ns=2, **self.options)
        self.assertFalse(self.calls)

    def test_invalid_reply_and_interruption_do_not_leave_pending_consent(self):
        for failure in (RuntimeError, KeyboardInterrupt):
            def check():
                if owner.status is not None:
                    if failure is KeyboardInterrupt:
                        raise KeyboardInterrupt
                    return False

            owner = self.owner(check)
            rid = owner.start(1, self.steps, now_ns=0, **self.options).run_id
            with self.assertRaises(failure):
                owner.approve(rid, 1)
            self.assertTrue(owner.reset(rid).state.terminal)
            self.assertFalse(self.calls)
