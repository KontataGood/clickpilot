import subprocess
import sys
from pathlib import Path
from unittest import TestCase

from clickpilot.adapters.command_preview import Button, CommandPreview, Edge, Modifier, Move
from clickpilot.adapters.input_guard import Admission, CleanupRequired, GuardError
from clickpilot.adapters.input_layout import INPUT_SIZE, LayoutRecorder, encode_x64
from clickpilot.adapters.windows_display import Monitor

CTRL = Modifier.LEFT_CTRL
SCREEN = (Monitor("main", 0, 0, 101, 101, 96),)


class LayoutTests(TestCase):
    def test_exact_images_including_unused_bytes(self):
        self.assertEqual(INPUT_SIZE, 40)
        for command, fields in (
            (Move(65535, 32768), {8: 255, 9: 255, 13: 128, 20: 1, 21: 192}),
            (Edge(Button.LEFT, True), {20: 2}), (Edge(Button.LEFT, False), {20: 4}),
            (Edge(Button.RIGHT, True), {20: 8}), (Edge(Button.RIGHT, False), {20: 16}),
            (Edge(CTRL, True), {0: 1, 8: 162}), (Edge(CTRL, False), {0: 1, 8: 162, 12: 2}),
            (Edge(Modifier.LEFT_SHIFT, False), {0: 1, 8: 160, 12: 2}),
        ):
            with self.subTest(command=command):
                self.assertEqual(encode_x64(command), bytes(fields.get(i, 0) for i in range(40)))
        with self.assertRaises(TypeError):
            encode_x64(bytes(40))

    def preview(self, permitted=True):
        self.images = []
        self.answers = iter(self.results)

        def sink(image):
            self.images.append(image)
            result = next(self.answers)
            if isinstance(result, Exception):
                raise result
            if result == "cancel":
                preview.stop()
                return 1
            return result

        state = Admission(emergency_registered=True, permitted=permitted, unlocked=True,
                          focused=True, geometry_current=True, available=True)
        self.recorder = LayoutRecorder(sink)
        preview = CommandPreview(snapshot=SCREEN, current=lambda: SCREEN, monitor="main",
                                 x=100, y=50, button=Button.RIGHT, modifiers=(CTRL,),
                                 check=lambda _: state, record=self.recorder)
        return preview

    def test_complete(self):
        self.results = [1] * 5
        self.preview().perform()
        self.assertEqual(self.recorder.confirmed, 5)
        self.assertEqual(self.images, list(map(encode_x64, (
            Move(65535, 32768), Edge(CTRL, True), Edge(Button.RIGHT, True),
            Edge(Button.RIGHT, False), Edge(CTRL, False)))))

    def test_partial_sequence_releases_only_owned(self):
        for reply in (0, 2, True, OSError()):
            with self.subTest(reply=reply):
                self.results = [1, 1, reply, 1]
                preview = self.preview()
                with self.assertRaises((GuardError, OSError)):
                    preview.perform()
                self.assertEqual(preview.blocked, reply != 0)
                with self.assertRaises(GuardError):
                    preview.perform()
                self.assertEqual(self.recorder.confirmed, 3)
                self.assertEqual(len(self.images), 4)
                self.assertEqual(self.images[-1], encode_x64(Edge(CTRL, False)))

    def test_cleanup_failure(self):
        self.results = [1, 1, 1, 0, 1]
        preview = self.preview()
        with self.assertRaises(CleanupRequired):
            preview.perform()
        self.assertTrue(preview.blocked)
        self.assertEqual(self.recorder.confirmed, 4)
        self.assertEqual(self.images[-1], encode_x64(Edge(CTRL, False)))

    def test_deny_zero_and_cancel(self):
        for granted, replies, count in ((False, [], 0), (True, [0], 0), (True, [1, "cancel", 1], 3)):
            self.results = replies
            with self.assertRaises(GuardError):
                self.preview(granted).perform()
            self.assertEqual(len(self.images), len(replies))
            self.assertEqual(self.recorder.confirmed, count)
        self.assertEqual(self.images[-1], encode_x64(Edge(CTRL, False)))

    def test_isolated_import(self):
        subprocess.run([sys.executable, "-I", "-B", "-S", "-c",
                        "import sys; sys.path.insert(0, 'src'); import clickpilot.adapters.input_layout; "
                        "assert {'ctypes','win32api','PySide6','pyautogui','pynput'}.isdisjoint(sys.modules)"],
                       cwd=Path(__file__).resolve().parents[1], timeout=10, check=True)
