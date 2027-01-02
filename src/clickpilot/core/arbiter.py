"""Single serialized owner. Only cancellation may interrupt a poll."""

from collections.abc import Callable, Sequence

from .actions import ActionPreview
from .lifecycle import RunEvent, RunState, RunStatistics
from .playback import PlanPreview, ScheduledRun, Step, prepare_plan
from .registry import ActionRegistry


class Busy(RuntimeError):
    """The slot is reserved, active or awaiting acknowledgement."""


class StaleCommand(RuntimeError):
    """Consumed start number or mismatched run identity."""


class RunArbiter:
    def __init__(
        self, session: str, registry: ActionRegistry, *,
        ensure_open: Callable[[], object] | None = None,
    ) -> None:
        if type(session) is not str or not session.strip():
            raise ValueError("Expected session identity")
        self._session = session
        self._registry = registry
        self._ensure_open = ensure_open
        self._last_start = 0
        self._current: ScheduledRun | None = None
        self._occupied = False

    @property
    def status(self) -> RunEvent | None:
        return self._current.status if self._current else None

    def preflight(
        self,
        steps: Sequence[Step],
        *,
        rounds: int,
        interval_ms: int,
        grants: frozenset[str],
        budget: int,
    ) -> PlanPreview:
        """Advisory only. Start checks its own inputs and requires consent."""
        plan, _ = prepare_plan(
            self._registry, steps, rounds=rounds, interval_ms=interval_ms,
            grants=grants, budget=budget,
        )
        return plan

    def _check_session(self) -> None:
        # Trusted synchronous query. Only normal completion with None admits.
        if self._ensure_open is not None and self._ensure_open() is not None:
            raise RuntimeError("Invalid session check result")

    def start(
        self,
        number: int,
        steps: Sequence[Step],
        *,
        rounds: int,
        interval_ms: int,
        grants: frozenset[str],
        budget: int,
        now_ns: int,
        expected_plan: PlanPreview | None = None,
    ) -> RunEvent:
        if type(number) is not int or number <= self._last_start:
            raise StaleCommand
        # Even declined requests cannot be replayed after the slot is released.
        self._last_start = number
        if self._occupied or self._current is not None:
            raise Busy
        self._occupied = True
        try:
            candidate = ScheduledRun(
                f"{self._session}:{number}",
                self._registry,
                steps,
                rounds=rounds,
                interval_ms=interval_ms,
                grants=grants,
                budget=budget,
                now_ns=now_ns,
            )
            if expected_plan is not None and (
                type(expected_plan) is not PlanPreview or candidate.plan != expected_plan
            ):
                raise ValueError("Plan changed since preflight")
            self._check_session()
            self._current = candidate
            return candidate.status
        finally:
            self._occupied = False

    def _match(self, run_id: str) -> ScheduledRun:
        run = self._current
        if type(run_id) is not str or run is None or run.status.run_id != run_id:
            raise StaleCommand
        return run

    def plan_preview(self, run_id: str) -> PlanPreview:
        """Full validated snapshot for the specific run, independent of consent."""
        return self._match(run_id).plan

    def preview(self, run_id: str) -> tuple[ActionPreview, ...]:
        return self._match(run_id).steps

    def events(self, run_id: str) -> tuple[RunEvent, ...]:
        return self._match(run_id).events

    def approve(self, run_id: str, now_ns: int) -> RunEvent:
        run = self._match(run_id)
        if self._ensure_open is None or run.status.state is not RunState.AWAITING_CONSENT:
            return run.approve(now_ns)
        if self._occupied:
            raise Busy
        self._occupied = True
        try:
            try:
                self._check_session()
            except BaseException:
                run.cancel(now_ns if type(now_ns) is int else run.status.at_ns)
                raise
            # A synchronous callback may already have withdrawn the request.
            if run.status.state.terminal:
                return run.status
            return run.approve(now_ns)
        finally:
            self._occupied = False

    def reject(self, run_id: str, now_ns: int, *, expired: bool = False) -> RunEvent:
        return self._match(run_id).reject(now_ns, expired=expired)

    def cancel(self, run_id: str, now_ns: int) -> RunEvent:
        return self._match(run_id).cancel(now_ns)

    def poll(self, run_id: str, now_ns: int, *, grants: frozenset[str]) -> RunEvent:
        run = self._match(run_id)
        if self._occupied:
            # ScheduledRun still processes revocation during nested polls.
            return run.poll(now_ns, grants=grants)
        self._occupied = True
        try:
            return run.poll(now_ns, grants=grants)
        finally:
            self._occupied = False

    def reset(self, run_id: str) -> RunEvent:
        run = self._match(run_id)
        if self._occupied or not run.status.state.terminal:
            raise Busy
        self._current = None
        return run.status

    def statistics(self, run_id: str) -> RunStatistics:
        return self._match(run_id).statistics
