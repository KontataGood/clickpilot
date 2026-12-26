"""Install inert modules before collection, including imports in legacy tests."""

import os
import sys
from enum import Enum
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest


def blocked(*args, **kwargs):
    pytest.fail("Unexpected desktop access outside the isolated fixture")


os.environ["QT_QPA_PLATFORM"] = "offscreen"
mouse = ModuleType("pyautogui")
keys = ModuleType("pynput")
for name in ("position", "click", "doubleClick"):
    setattr(mouse, name, blocked)
keyboard = SimpleNamespace(
    Listener=blocked,
    KeyCode=type("KeyCode", (), {}),
    Key=Enum(
        "Key",
        "space tab enter esc backspace delete insert home end "
        "page_up page_down up down left right f5 f6",
    ),
)
keys.keyboard = keyboard
sys.modules.update(pyautogui=mouse, pynput=keys)


class ManualTimer:
    """One simulated deadline per tick. Never schedule work on Qt."""

    def __init__(self, parent):
        self.timeout = SimpleNamespace(connect=self.connect)
        self.now = 0
        self.deadline = None

    def connect(self, callback):
        self.callback = callback

    def setInterval(self, interval):
        self.interval = interval

    def start(self, interval):
        self.interval = interval
        self.deadline = self.now + interval

    def stop(self):
        self.deadline = None

    def advance(self, milliseconds):
        assert milliseconds >= 0
        end = self.now + milliseconds
        while self.deadline is not None and self.deadline <= end:
            self.now = self.deadline
            self.deadline += self.interval
            self.callback()
        self.now = end


class Listener:
    def __init__(self, on_press, on_release):
        self.press = on_press
        self.release = on_release
        self.active = False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def tap(self, key):
        assert self.active
        self.press(key)
        self.release(key)


@pytest.fixture
def desktop(monkeypatch):
    from clickpilot import clicker

    assert clicker.pyautogui is mouse
    calls = Mock()
    calls.position.return_value = (-12, 31)
    for name in ("click", "doubleClick", "position"):
        monkeypatch.setattr(mouse, name, getattr(calls, name))
    monkeypatch.setattr(clicker, "QTimer", ManualTimer)
    monkeypatch.setattr(keyboard, "Listener", Listener)
    return SimpleNamespace(mouse=calls, key=keyboard.Key)
