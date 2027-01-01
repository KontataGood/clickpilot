from dataclasses import fields, replace
from unittest import TestCase

from clickpilot.adapters.input_guard import Admission, CleanupRequired, GuardError, InputGuard

READY = Admission(emergency_registered=True, permitted=True, unlocked=True,
                  focused=True, geometry_current=True, available=True)
PAIR = ("a", "b")


class GuardTests(TestCase):
    def setUp(self):
        self.trace = []

    def change(self, name, down):
        self.trace.append((name, down))
        return 1

    def test_fail_closed_for_missing_or_non_boolean_confirmation(self):
        for field in fields(READY):
            for value in (False, None, 1):
                with self.subTest(field=field.name, value=value):
                    state = replace(READY, **{field.name: value})
                    guard = InputGuard(lambda _: state, self.change)
                    with self.assertRaises(GuardError):
                        guard.perform(PAIR)
                    self.assertFalse(self.trace)

    def test_loss_between_acquisitions_only_releases_owned(self):
        for field in fields(READY):
            self.trace.clear()
            unsafe = replace(READY, **{field.name: False})
            guard = InputGuard(lambda r: READY if r == "a" else unsafe, self.change)
            with self.assertRaises(GuardError):
                guard.perform(PAIR)
            self.assertEqual(self.trace, [("a", True), ("a", False)])

    def test_stop_inside_check_or_after_acceptance(self):
        for stage in ("check", "change"):
            self.trace.clear()

            def check(_):
                if stage == "check":
                    guard.stop()
                return READY

            def change(name, down):
                guard.stop()
                return self.change(name, down)

            guard = InputGuard(check, change)
            for _ in range(2):
                with self.assertRaises(GuardError):
                    guard.perform(PAIR)
            self.assertEqual(self.trace, [] if stage == "check" else [("a", True), ("a", False)])

    def test_partial_and_unknown_result(self):
        for result in (0, 2, True, None, OSError()):
            self.trace.clear()

            def change(name, down):
                self.change(name, down)
                if name == "b":
                    if isinstance(result, OSError):
                        raise result
                    return result
                return 1

            guard = InputGuard(lambda _: READY, change)
            with self.assertRaises((GuardError, OSError)):
                guard.perform(PAIR)
            self.assertEqual(guard.blocked, result != 0)
            with self.assertRaises(GuardError):
                guard.perform(PAIR)
            self.assertEqual(self.trace, [("a", True), ("b", True), ("a", False)])

    def test_failed_release_continues_then_blocks_restart(self):
        for result in (0, OSError()):
            self.trace.clear()

            def change(name, down):
                self.change(name, down)
                if name == "b" and not down:
                    if isinstance(result, OSError):
                        raise result
                    return result
                return 1

            guard = InputGuard(lambda _: READY, change)
            for _ in range(2):
                with self.assertRaises(CleanupRequired):
                    guard.perform(PAIR)
            self.assertTrue(guard.blocked)
            self.assertEqual(self.trace, [("a", True), ("b", True), ("b", False), ("a", False)])

    def test_no_nested_ownership_or_ambiguous_release(self):
        def check(_):
            with self.assertRaises(GuardError):
                guard.perform(("nested",))
            return READY

        guard = InputGuard(check, self.change)
        with self.assertRaises(ValueError):
            guard.perform(("a", "a"))
        guard.perform(PAIR)
        self.assertEqual(self.trace, [("a", True), ("b", True), ("b", False), ("a", False)])

    def test_arbiter_cancel_and_cleanup_failure_across_reset(self):
        from clickpilot.core.actions import ActionKey, ActionSpec
        from clickpilot.core.arbiter import RunArbiter
        from clickpilot.core.lifecycle import RunState
        from clickpilot.core.registry import ActionRegistry, Registration

        for fail_release in (False, True):
            self.trace.clear()

            def change(name, down):
                self.change(name, down)
                if down:
                    guard.stop()
                    owner.cancel(rid, 50_000_000)
                return 1 if down or not fail_release else 0

            guard = InputGuard(lambda _: READY, change)
            key = ActionKey("test.guard", 1)
            grants = frozenset({"trace.local"})
            spec = ActionSpec(key, (), grants, 1)
            entry = Registration(spec, lambda _: lambda: guard.perform(("a",)))
            owner = RunArbiter("test", ActionRegistry([entry]))
            for n in (1, 2):
                rid = owner.start(n, [(key, {})], rounds=2, interval_ms=50,
                                  grants=grants, budget=2, now_ns=0).run_id
                owner.approve(rid, 0)
                end = owner.poll(rid, 50_000_000, grants=grants)
                expected = RunState.FAILED if fail_release or n == 2 else RunState.CANCELLED
                self.assertIs(end.state, expected)
                self.assertIs(owner.poll(rid, 100_000_000, grants=grants), end)
                self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
                owner.reset(rid)
            self.assertEqual(self.trace, [("a", True), ("a", False)])
            self.assertEqual(guard.blocked, fail_release)
