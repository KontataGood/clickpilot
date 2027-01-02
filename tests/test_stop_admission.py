"""One owner, one external stop producer. No clock sleeps or native calls."""

from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch

from clickpilot.adapters import input_layout
from clickpilot.adapters.command_preview import Button, CommandPreview, Edge, Modifier, Move
from clickpilot.adapters.input_guard import Admission, CleanupRequired, GuardError
from clickpilot.adapters.windows_display import Monitor
from clickpilot.core.actions import ActionKey, ActionSpec
from clickpilot.core.arbiter import Busy, RunArbiter
from clickpilot.core.lifecycle import RunState
from clickpilot.core.registry import ActionRegistry, Registration

READY = Admission(emergency_registered=True, permitted=True, unlocked=True,
                  focused=True, geometry_current=True, available=True)
DESKTOP = (Monitor("fake", 0, 0, 101, 101, 96),)
CTRL = Modifier.LEFT_CTRL
MOVE = Move(32768, 32768)
DOWN = Edge(Button.RIGHT, True)
KEY = Edge(CTRL, True)
UP = Edge(CTRL, False)
ENCODE = input_layout.encode_x64


class StopTests(TestCase):
    def exercise(self, boundary, expected):
        requested, closed = Event(), Event()
        writes = []

        def interrupt():
            requested.set()
            if not closed.wait(5):
                raise TimeoutError("Stop did not return")

        def encode(command):
            payload = ENCODE(command)
            if boundary == command:
                interrupt()
            return payload

        def sink(payload):
            writes.append(payload)
            if boundary == "inflight" and payload == ENCODE(KEY):
                interrupt()
            return 1

        recorder = input_layout.LayoutRecorder(sink)
        preview = CommandPreview(snapshot=DESKTOP, current=lambda: DESKTOP, monitor="fake",
                                 x=50, y=50, button=Button.RIGHT, modifiers=(CTRL,),
                                 check=lambda _: READY, record=recorder)
        key = ActionKey("test.stop", 1)
        grants = frozenset({"trace.local"})
        entry = Registration(ActionSpec(key, (), grants, 1), lambda _: preview.perform)
        owner = RunArbiter("session", ActionRegistry([entry]), ensure_open=recorder.ensure_open)
        rid = owner.start(1, [(key, {})], rounds=2, interval_ms=50, grants=grants,
                          budget=2, now_ns=0).run_id
        owner.approve(rid, 0)

        def stop():
            if requested.wait(5):
                recorder.stop()
                recorder.stop()
                closed.set()

        thread = Thread(target=stop, daemon=True)
        thread.start()
        try:
            with patch.object(input_layout, "encode_x64", encode):
                end = owner.poll(rid, 50_000_000, grants=grants)
        finally:
            thread.join(6)
        self.assertFalse(thread.is_alive())
        self.assertTrue(closed.is_set())
        self.assertEqual(writes, list(map(ENCODE, expected)))
        self.assertEqual(recorder.confirmed, len(expected))
        self.assertFalse(recorder.blocked)
        self.assertIs(end.state, RunState.FAILED)
        self.assertIs(owner.cancel(rid, 60_000_000), end)
        self.assertIs(owner.poll(rid, 100_000_000, grants=grants), end)
        self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
        with self.assertRaises(GuardError):
            recorder.ensure_open()

    def test_stop_during_move_encoding(self):
        self.exercise(MOVE, [])

    def test_stop_between_encoding_and_button_admission(self):
        self.exercise(DOWN, [MOVE, KEY, UP])

    def test_already_entered_sink_can_finish_and_release(self):
        self.exercise("inflight", [MOVE, KEY, UP])


class DrainTests(TestCase):
    def test_stop_with_outstanding_result(self):
        for result in ("accepted", "refused", "unknown", "release_failed"):
            with self.subTest(result=result):
                self.exercise(result)

    def exercise(self, result):
        # Only the owner touches the arbiter. The other thread can only stop.
        stages = [(Event(), Event()) for _ in range(2)]
        trace = []
        checkpoints = []
        key = ActionKey("test.drain", 1)
        grants = frozenset({"trace.local"})
        options = dict(rounds=2, interval_ms=50, grants=grants, budget=2, now_ns=0)
        steps = [(key, {})]
        tick = 50_000_000

        def checkpoint(index):
            entered, stopped = stages[index]
            if index == 0:
                # Before stop, only the shared busy flag can exclude this owner.
                with self.assertRaises(GuardError):
                    contender.start(1, steps, **options)
            entered.set()
            if not stopped.wait(5):
                raise TimeoutError("Stop waited for the sink")
            state = owner.cancel(rid, tick)
            with self.assertRaises(Busy):
                owner.reset(rid)
            with self.assertRaises(Busy):
                owner.start(2 + index, steps, **options)
            with self.assertRaises(GuardError):
                contender.start(2 + index, steps, **options)
            # Missing checkpoints also catch assertions swallowed by dispatch.
            checkpoints.append((state.state, recorder.confirmed, contender.status))

        def sink(image):
            trace.append(image)
            if image == ENCODE(DOWN):
                checkpoint(0)
                trace.append("down-result")
                if result == "unknown":
                    raise OSError("No acknowledgement")
                return int(result != "refused")
            if image == ENCODE(UP):
                checkpoint(1)
                trace.append("cleanup-result")
            return int(not (result == "release_failed" and image == ENCODE(Edge(Button.RIGHT, False))))

        recorder = input_layout.LayoutRecorder(sink)
        preview = CommandPreview(snapshot=DESKTOP, current=lambda: DESKTOP, monitor="fake",
                                 x=50, y=50, button=Button.RIGHT, modifiers=(CTRL,),
                                 check=lambda _: READY, record=recorder)
        entry = Registration(ActionSpec(key, (), grants, 1), lambda _: preview.perform)
        registry = ActionRegistry([entry])
        owner = RunArbiter("first", registry, ensure_open=recorder.ensure_open)
        contender = RunArbiter("other", registry, ensure_open=recorder.ensure_open)
        rid = owner.start(1, steps, **options).run_id
        owner.approve(rid, 0)

        def stop():
            for entered, stopped in stages:
                if not entered.wait(5):
                    return
                recorder.stop()
                stopped.set()

        thread = Thread(target=stop, daemon=True)
        thread.start()
        try:
            end = owner.poll(rid, tick, grants=grants)
        finally:
            thread.join(6)
        self.assertFalse(thread.is_alive())
        expected = [ENCODE(MOVE), ENCODE(KEY), ENCODE(DOWN), "down-result"]
        if result in ("accepted", "release_failed"):
            expected.append(ENCODE(Edge(Button.RIGHT, False)))
        expected.extend([ENCODE(UP), "cleanup-result"])
        count = {"accepted": 5, "release_failed": 4, "refused": 3, "unknown": 3}[result]
        self.assertEqual(checkpoints, [(RunState.STOPPING, 2, None),
                                       (RunState.STOPPING, count - 1, None)])
        self.assertEqual(recorder.confirmed, count)
        self.assertIs(end.state, RunState.CANCELLED if result == "accepted" else RunState.FAILED)
        self.assertIs(owner.poll(rid, tick * 2, grants=grants), end)
        self.assertEqual([e for e in owner.events(rid) if e.state.terminal], [end])
        self.assertIs(owner.reset(rid), end)
        recovery = result in ("unknown", "release_failed")
        self.assertEqual(recorder.blocked, recovery)
        with self.assertRaises(CleanupRequired if recovery else GuardError):
            owner.start(4, steps, **options)
        self.assertIsNone(owner.status)
        self.assertEqual(trace, expected)
