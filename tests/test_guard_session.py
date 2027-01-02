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
