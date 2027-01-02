from dataclasses import replace
from unittest import TestCase

from clickpilot.adapters.command_preview import Button
from clickpilot.adapters.input_guard import Admission, GuardError
from clickpilot.adapters.input_layout import LayoutRecorder
from clickpilot.adapters.preview_session import PreviewSession
from clickpilot.adapters.windows_display import Monitor
from clickpilot.core.actions import ActionKey, ActionSpec
from clickpilot.core.lifecycle import RunState

DISPLAY = (Monitor("test", 0, 0, 101, 101, 96),)
READY = Admission(emergency_registered=True, permitted=True, unlocked=True,
                  focused=True, geometry_current=True, available=True)
SPEC = ActionSpec(ActionKey("test.preview", 1), (), frozenset({"trace.local"}), 1)
STEPS = [(SPEC.key, {})]
OPTIONS = dict(rounds=1, interval_ms=50, grants=SPEC.requires, budget=1)


class PreviewSessionTests(TestCase):
    def setUp(self):
        self.writes = []
        self.recorder = LayoutRecorder(lambda data: self.writes.append(data) or 1)

    def make(self, **kwargs):
        return PreviewSession(
            "test", SPEC, recorder=self.recorder, snapshot=DISPLAY, current=lambda: DISPLAY,
            monitor="test", x=1, y=1, button=Button.LEFT, modifiers=(), **kwargs,
        )

    def test_no_registration_no_publication(self):
        for options in ({}, {"check": lambda _: None}, {"check": lambda _: object()},
                        *({"check": lambda _, v=v: replace(READY, emergency_registered=v)}
                          for v in (False, None, 1, "yes"))):
            with self.subTest(options=options):
                owner = self.make(**options).owner
                plan = owner.preflight(STEPS, **OPTIONS)
                with self.assertRaises(GuardError):
                    owner.start(1, STEPS, expected_plan=plan, now_ns=0, **OPTIONS)
                self.assertIsNone(owner.status)
                self.assertFalse(self.writes)

    def test_revoked_during_consent(self):
        self.revoke(before_consent=True)

    def test_revoked_before_first_record(self):
        self.revoke(before_consent=False)

    def revoke(self, before_consent):
        state = READY
        session = self.make(check=lambda _: state)
        owner = session.owner
        rid = owner.start(1, STEPS, now_ns=0, **OPTIONS).run_id
        if before_consent:
            state = None
            with self.assertRaises(GuardError):
                owner.approve(rid, 0)
            expected = RunState.REJECTED
        else:
            owner.approve(rid, 0)
            state = replace(READY, emergency_registered=False)
            expected = RunState.FAILED
        end = owner.poll(rid, 50_000_000, grants=SPEC.requires)
        self.assertIs(end.state, expected)
        self.assertIs(session.close(60_000_000), end)
        self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
        self.assertFalse(self.writes)

    def test_stop_during_provider_check_prevents_publication(self):
        def check(_):
            self.recorder.stop()
            return READY

        owner = self.make(check=check).owner
        with self.assertRaises(GuardError):
            owner.start(1, STEPS, now_ns=0, **OPTIONS)
        self.assertIsNone(owner.status)
        self.assertFalse(self.writes)

    def test_close_cancels_and_stays_closed_across_recomposition(self):
        session = self.make(check=lambda _: READY)
        owner = session.owner
        rid = owner.start(1, STEPS, now_ns=0, **OPTIONS).run_id
        owner.approve(rid, 0)
        end = session.close(1)
        self.assertIs(end.state, RunState.CANCELLED)
        self.assertIs(session.close(2), end)
        owner.reset(rid)
        self.assertIsNone(session.close(3))
        with self.assertRaises(GuardError):
            self.make(check=lambda _: READY).owner.start(2, STEPS, now_ns=4, **OPTIONS)
        self.assertFalse(self.writes)
