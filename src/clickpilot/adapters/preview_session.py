"""Trusted assembly for one fixed memory target, with no device defaults."""

from collections.abc import Callable

from ..core.actions import ActionSpec
from ..core.arbiter import RunArbiter
from ..core.lifecycle import RunEvent
from ..core.registry import ActionRegistry, Registration
from .command_preview import Button, CommandPreview, Modifier
from .input_guard import Admission, GuardError
from .input_layout import LayoutRecorder
from .windows_display import Monitor


class PreviewSession:
    def __init__(
        self, session: str, spec: ActionSpec, *, recorder: LayoutRecorder,
        snapshot: tuple[Monitor, ...], current: Callable[[], tuple[Monitor, ...]],
        monitor: str, x: int, y: int, button: Button, modifiers: tuple[Modifier, ...],
        check: Callable[[str], Admission | None] | None = None,
    ) -> None:
        if type(recorder) is not LayoutRecorder or spec.fields:
            raise ValueError("Expected a shared recorder and fixed action")

        def admission(resource: str) -> Admission:
            state = check(resource) if check is not None else None
            if type(state) is not Admission or not state.allows():
                raise GuardError("No positive admission")
            return state

        def ensure_open() -> None:
            recorder.ensure_open()
            admission("MOVE")
            # The provider may have synchronously closed this same session.
            recorder.ensure_open()

        preview = CommandPreview(
            snapshot=snapshot, current=current, monitor=monitor, x=x, y=y,
            button=button, modifiers=modifiers, check=admission, record=recorder,
        )
        entry = Registration(spec, lambda _: preview.perform)
        self._recorder = recorder
        self._owner = RunArbiter(session, ActionRegistry([entry]), ensure_open=ensure_open)

    @property
    def owner(self) -> RunArbiter:
        return self._owner

    def close(self, now_ns: int) -> RunEvent | None:
        """Owner only. The external stop producer uses recorder.stop()."""
        self._recorder.stop()
        event = self._owner.status
        return None if event is None else self._owner.cancel(event.run_id, now_ns)
