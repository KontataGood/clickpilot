"""Single-owner application lifecycle. All times come from the caller."""

from collections import deque

from .lifecycle import RunEvent, RunState
from .registry import Handler


class Run:
    """One validated run. No worker, I/O, callback subscriptions or automatic starts."""

    def __init__(self, run_id: str, *, now_ns: int) -> None:
        if type(run_id) is not str or not run_id.strip():
            raise ValueError("A run identifier is required")
        if type(now_ns) is not int:
            raise TypeError("Expected integer nanoseconds")
        self._events: deque[RunEvent] = deque(maxlen=64)
        self._events.append(
            RunEvent(run_id, 1, now_ns, RunState.VALIDATED, "validated")
        )
        self._busy = False
        self._move(RunState.AWAITING_CONSENT, now_ns, "consent_required")

    @property
    def status(self) -> RunEvent:
        return self._events[-1]

    @property
    def events(self) -> tuple[RunEvent, ...]:
        return tuple(self._events)

    @property
    def dropped(self) -> int:
        return self.status.seq - len(self._events)

    def _emit(
        self,
        state: RunState,
        now_ns: int,
        code: str,
        *,
        attempt: int = 0,
        success: int = 0,
        error: int = 0,
    ) -> RunEvent:
        old = self.status
        if type(now_ns) is not int:
            raise TypeError("Expected integer nanoseconds")
        if now_ns < old.at_ns:
            raise ValueError("Monotonic time moved backwards")
        event = RunEvent(
            old.run_id,
            old.seq + 1,
            now_ns,
            state,
            code,
            old.attempts + attempt,
            old.succeeded + success,
            old.errors + error,
            now_ns
            if old.state is RunState.AWAITING_CONSENT and state is RunState.RUNNING
            else old.started_ns,
        )
        self._events.append(event)
        return event

    def _move(
        self,
        state: RunState,
        now_ns: int,
        code: str,
        *,
        success: int = 0,
        error: int = 0,
    ) -> RunEvent:
        if not self.status.state.allows(state):
            raise ValueError(f"Invalid transition: {self.status.state} -> {state}")
        return self._emit(state, now_ns, code, success=success, error=error)

    def approve(self, now_ns: int) -> RunEvent:
        return self._move(RunState.RUNNING, now_ns, "approved")

    def reject(self, now_ns: int, *, expired: bool = False) -> RunEvent:
        return self._move(
            RunState.REJECTED, now_ns, "expired" if expired else "declined"
        )

    def complete(self, now_ns: int) -> RunEvent:
        if self._busy:
            raise RuntimeError("Cannot complete an in-flight action")
        return self._move(RunState.COMPLETED, now_ns, "completed")

    def cancel(self, now_ns: int) -> RunEvent:
        state = self.status.state
        if state.terminal or state is RunState.STOPPING:
            return self.status
        if type(now_ns) is not int:
            raise TypeError("Expected integer nanoseconds")
        # A delayed request still closes the gate. Never backdate its event.
        now_ns = max(now_ns, self.status.at_ns)
        if state is RunState.AWAITING_CONSENT:
            return self._move(RunState.REJECTED, now_ns, "withdrawn")
        self._move(RunState.STOPPING, now_ns, "cancel_requested")
        if self._busy:
            return self.status
        return self._move(RunState.CANCELLED, now_ns, "cancelled")

    def preparation_failed(self, now_ns: int) -> RunEvent:
        """Fail before admission, without counting an attempted dispatch."""
        if self._busy or self.status.state is not RunState.RUNNING:
            raise RuntimeError("No pending preparation")
        return self._move(RunState.FAILED, now_ns, "preparation_failed", error=1)

    def dispatch(self, handler: Handler, *, now_ns: int) -> bool:
        """Return whether the admitted synchronous test action finished successfully."""
        if self._busy or self.status.state is not RunState.RUNNING:
            return False
        self._emit(RunState.RUNNING, now_ns, "attempt", attempt=1)
        self._busy = True
        try:
            handler()
        except BaseException as exc:
            self._move(RunState.FAILED, self.status.at_ns, "handler_failed", error=1)
            if not isinstance(exc, Exception):
                raise
            return False
        finally:
            self._busy = False

        return self._finish_action()

    def _finish_action(self) -> bool:
        # The handler may have called cancel() while it owned the slot.
        if self.status.state is RunState.STOPPING:
            self._move(RunState.CANCELLED, self.status.at_ns, "cancelled", success=1)
        else:
            self._emit(RunState.RUNNING, self.status.at_ns, "succeeded", success=1)
        return True
