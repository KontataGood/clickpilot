from unittest.mock import call

import pytest

from clickpilot.clicker import Clicker


@pytest.mark.parametrize("kind", ["left", "right", "double"])
def test_ticks_and_duplicate_commands(desktop, kind):
    engine = Clicker()
    events = []
    engine.status_changed.connect(events.append)
    engine.click_performed.connect(lambda: events.append("tick"))
    engine.configure(-12, 31, 5, kind, "ms")
    engine.start()
    engine._timer.advance(4)
    engine.start()
    assert not desktop.mouse.mock_calls
    engine._timer.advance(6)
    engine.stop()
    engine.stop()
    engine._timer.advance(50)
    engine._click()  # Late queued delivery.
    expected = (
        call.doubleClick(x=-12, y=31)
        if kind == "double"
        else call.click(x=-12, y=31, button=kind)
    )
    assert desktop.mouse.mock_calls == [expected, expected]
    assert events == [True, "tick", "tick", False]


def test_reconfigure_and_limits(desktop):
    engine = Clicker()
    engine.configure(0, 0, 1, "left", "ms")
    engine.start()
    engine.configure(1, 2, 1440, "right", "min")
    assert not engine.is_running and engine.interval_ms == 86_400_000
    engine.start()
    engine._timer.advance(86_399_999)
    with pytest.raises(ValueError):
        engine.configure(1, 2, 86_400_001, "left", "ms")
    assert not engine.is_running
    engine._timer.advance(1)
    assert not desktop.mouse.mock_calls


def test_missing_point_then_input_failure(desktop):
    engine = Clicker()
    events = []
    engine.status_changed.connect(events.append)
    engine.error_occurred.connect(events.append)
    engine.click_performed.connect(lambda: events.append("unexpected"))
    engine.start()
    assert not engine.is_running and len(events) == 1
    desktop.mouse.click.side_effect = OSError("offline")
    engine.configure(0, 0, 1, "left")
    engine.start()
    engine._timer.advance(5000)
    desktop.mouse.click.assert_called_once()
    assert events[1:3] == [True, False]
    assert len(events) == 4 and "offline" in events[-1]
    assert not engine.is_running
