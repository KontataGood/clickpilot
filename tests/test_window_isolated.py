import logging
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from clickpilot import activity_log, config, main


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    assert instance.platformName() == "offscreen"
    return instance


@pytest.fixture
def window(app, desktop, tmp_path, monkeypatch):
    for module in (config, activity_log):
        monkeypatch.setattr(module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(activity_log, "LOG_FILE", tmp_path / "activity.log")
    logger = logging.Logger("isolated")  # noqa: LOG001 - private to this fixture
    monkeypatch.setattr(
        activity_log,
        "logging",
        SimpleNamespace(
            getLogger=lambda name: logger,
            INFO=logging.INFO,
            Formatter=logging.Formatter,
        ),
    )
    tray = Mock()
    tray.setIcon.side_effect = lambda icon: setattr(tray.icon, "return_value", icon)
    tray.setContextMenu.side_effect = lambda menu: setattr(
        tray.contextMenu, "return_value", menu
    )
    monkeypatch.setattr(main, "QSystemTrayIcon", Mock(return_value=tray))
    monkeypatch.setattr(main, "QMessageBox", Mock())
    config.save_config(config.save_profile(config.load_config(), "second"))
    try:
        ui = main.MainWindow()
        yield ui
        ui._allow_exit = True
        ui.close()
        ui.deleteLater()
    finally:
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()


def test_selection_profile_tray_and_exit(window, desktop):
    listener = window.keyboard_listener
    listener.tap(desktop.key.f5)
    desktop.mouse.position.assert_not_called()
    window.begin_point_selection()
    listener.tap(desktop.key.f5)
    assert config.load_config()["x"] == -12
    listener.tap(desktop.key.f6)
    window.clicker._timer.advance(5000)
    desktop.mouse.click.assert_called_once_with(x=-12, y=31, button="left")
    assert window.click_count == 1
    window.on_profile_changed(config.DEFAULT_PROFILE_NAME)
    assert window.config["active_profile"] == "second"
    main.QMessageBox.information.assert_called_once()
    event = Mock()
    window.tray_icon.isVisible.return_value = True
    window.closeEvent(event)
    event.ignore.assert_called_once()
    assert listener.active and window.clicker.is_running
    listener.tap(desktop.key.f6)
    window.on_profile_changed(config.DEFAULT_PROFILE_NAME)
    assert window.config["x"] is None
    window._allow_exit = True
    window.closeEvent(event)
    event.accept.assert_called_once()
    assert not listener.active and not window.clicker.is_running


@pytest.mark.parametrize(
    "setting,key", [("point_hotkey", "F6"), ("toggle_hotkey", "F5")]
)
def test_reject_conflicting_assignment_before_saving(window, setting, key):
    original = config.CONFIG_FILE.read_bytes()
    window.begin_hotkey_capture(setting)
    window.on_hotkey_captured(setting, key)
    main.QMessageBox.warning.assert_called_once()
    assert window._capturing_hotkey is None
    assert window.config["point_hotkey"] == window.point_hotkey_button.text() == "F5"
    assert window.config["toggle_hotkey"] == window.toggle_hotkey_button.text() == "F6"
    assert config.CONFIG_FILE.read_bytes() == original


def test_repair_existing_conflict(window):
    window.config["point_hotkey"] = "F6"
    window.save_settings()
    assert config.load_config()["point_hotkey"] == "F6"
    window.on_hotkey_captured("point_hotkey", "F5")
    saved = config.load_config()
    assert saved["point_hotkey"] == "F5"
    assert saved["toggle_hotkey"] == "F6"
    main.QMessageBox.warning.assert_not_called()


def test_run_key_isolated(window, monkeypatch):
    import sys

    registry = Mock()
    registry.OpenKey.side_effect = lambda *args: nullcontext("key")
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(
        main,
        "sys",
        SimpleNamespace(
            platform="win32", frozen=True, executable="C:/Test App/ClickPilot.exe"
        ),
    )
    window.set_autostart(True)
    registry.SetValueEx.assert_called_once_with(
        "key", "ClickPilot", 0, registry.REG_SZ, '"C:/Test App/ClickPilot.exe"'
    )
    assert config.load_config()["autostart"]
    window.set_autostart(False)
    registry.DeleteValue.assert_called_once_with("key", "ClickPilot")
    assert not config.load_config()["autostart"]


def test_log_rotation_export_and_clear(window, tmp_path):
    log = window.activity_logger
    (handler,) = log.logger.handlers
    handler.maxBytes = 120
    log.log("a" * 150)
    log.log("latest")
    archive = tmp_path / "activity.log.1"
    assert "a" * 150 in archive.read_text(encoding="utf-8")
    target = tmp_path / "export.txt"
    log.export_log(str(target))
    assert "latest" in target.read_text(encoding="utf-8")
    assert target.read_bytes() == activity_log.LOG_FILE.read_bytes()
    log.clear_log()
    assert not log.read_recent() and archive.exists()


def test_smoke_mode_exits_without_listener_or_input(window, desktop, monkeypatch):
    import sys

    # Use the same isolated paths, but construct a fresh window through main().
    window.keyboard_listener.stop()
    listener = Mock(side_effect=AssertionError("unexpected global listener"))
    monkeypatch.setattr(main.keyboard, "Listener", listener)
    monkeypatch.setattr(sys, "argv", ["ClickPilot", "--smoke-test"])
    monkeypatch.setattr(
        main, "QApplication", Mock(return_value=QApplication.instance())
    )
    # Route quit_application through the existing offscreen QApplication.
    main.QApplication.instance.return_value = QApplication.instance()
    watchdog = main.QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: QApplication.instance().exit(2))
    watchdog.start(5000)
    try:
        with pytest.raises(SystemExit) as result:
            main.main()
    finally:
        watchdog.stop()
    assert result.value.code == 0
    listener.assert_not_called()
    assert not desktop.mouse.mock_calls
    assert "SMOKE_READY" in activity_log.LOG_FILE.read_text(encoding="utf-8")
