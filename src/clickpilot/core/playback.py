"""Finite, single-owner playback for trusted in-memory test adapters only."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .actions import ActionKey, ActionPreview, Scalar
from .execution import Run
from .lifecycle import RunEvent, RunState, RunStatistics
from .registry import ActionRegistry
from .schedule import PeriodicSchedule

type Step = tuple[ActionKey, Mapping[str, Scalar]]


@dataclass(frozen=True, slots=True)
class PlanPreview:
    steps: tuple[ActionPreview, ...]
    rounds: int
    interval_ms: int
    required: frozenset[str]
    max_cost: int
    budget: int
    catalog_generation: object = field(repr=False)

    @property
    def max_actions(self) -> int:
        return len(self.steps) * self.rounds


def prepare_plan(
    registry: ActionRegistry,
    steps: Sequence[Step],
    *,
    rounds: int,
    interval_ms: int,
    grants: frozenset[str],
    budget: int,
) -> tuple[PlanPreview, PeriodicSchedule]:
    """Validate a finite plan without binding a handler or allocating a run."""
    if type(rounds) is not int or rounds < 1:
        raise ValueError("Expected positive rounds")
    if type(budget) is not int or budget < 1:
        raise ValueError("Expected positive budget")
    schedule = PeriodicSchedule(start_ns=0, interval_ms=interval_ms)
    generation = registry.generation
    remaining = budget
    checked: list[ActionPreview] = []
    for key, args in steps:
        preview = registry.preview(
            key, args, grants=grants, budget=remaining // rounds
        )
        remaining -= preview.spec.cost * rounds
        checked.append(preview)
    if not checked:
        raise ValueError("Empty plan")
    if registry.generation is not generation:
        raise ValueError("Catalog changed during validation")
    plan = PlanPreview(
        tuple(checked),
        rounds,
        interval_ms,
        frozenset(p for step in checked for p in step.spec.requires),
        budget - remaining,
        budget,
        generation,
    )
    return plan, schedule


class ScheduledRun:
    """One constant cadence. Missed opportunities never drop or reorder steps."""

    def __init__(
        self,
        run_id: str,
        registry: ActionRegistry,
        steps: Sequence[Step],
        *,
        rounds: int,
        interval_ms: int,
        grants: frozenset[str],
        budget: int,
        now_ns: int,
    ) -> None:
        plan, self._schedule = prepare_plan(
            registry, steps, rounds=rounds, interval_ms=interval_ms,
            grants=grants, budget=budget,
        )
        self._plan = plan
        self._remaining = budget
        self._registry = registry
        self._run = Run(run_id, now_ns=now_ns)
        self._origin = 0
        self._polling = False
        self._skipped = 0

    @property
    def plan(self) -> PlanPreview:
        return self._plan

    @property
    def steps(self) -> tuple[ActionPreview, ...]:
        return self._plan.steps

    @property
    def status(self) -> RunEvent:
        return self._run.status

    @property
    def events(self) -> tuple[RunEvent, ...]:
        return self._run.events

    @property
    def skipped(self) -> int:
        return self._skipped

    @property
    def remaining_budget(self) -> int:
        return self._remaining

    @property
    def next_ns(self) -> int | None:
        if self.status.state is RunState.RUNNING:
            return self._origin + self._schedule.next_ns
        return None

    def approve(self, now_ns: int) -> RunEvent:
        event = self._run.approve(now_ns)
        self._origin = now_ns
        return event

    def reject(self, now_ns: int, *, expired: bool = False) -> RunEvent:
        return self._run.reject(now_ns, expired=expired)

    def cancel(self, now_ns: int) -> RunEvent:
        # The scheduler advances before a factory can reenter, even without an event.
        if self.status.state is RunState.RUNNING and type(now_ns) is int:
            now_ns = max(now_ns, self._origin + self._schedule.last_seen_ns)
        return self._run.cancel(now_ns)

    def poll(self, now_ns: int, *, grants: frozenset[str]) -> RunEvent:
        if self.status.state is not RunState.RUNNING:
            return self.status
        if type(now_ns) is not int:
            raise TypeError("Expected integer nanoseconds")
        if type(grants) is not frozenset or not self._plan.required.issubset(grants):
            return self.cancel(now_ns)
        # A reentrant notification can revoke admission, never consume a tick.
        if self._polling:
            return self.status
        tick = self._schedule.poll(now_ns - self._origin)
        if tick is None:
            return self.status
        self._skipped += tick.skipped
        self._polling = True
        try:
            return self._dispatch_next(now_ns, grants)
        finally:
            self._polling = False

    def _catalog_ready(self) -> bool:
        # A registry callback may revoke admission during the generation read.
        generation = self._registry.generation
        if self.status.state is not RunState.RUNNING:
            return False
        if generation is not self._plan.catalog_generation:
            raise ValueError("Catalog changed during preparation")
        return True

    def _dispatch_next(self, now_ns: int, grants: frozenset[str]) -> RunEvent:
        step = self._plan.steps[self.status.succeeded % len(self._plan.steps)]
        try:
            if not self._catalog_ready():
                return self.status
            handler = self._registry.bind(
                step.spec.key,
                dict(step.arguments),
                grants=grants,
                budget=self._remaining,
            )
            if self.status.state is not RunState.RUNNING or not self._catalog_ready():
                return self.status
        except BaseException as exc:
            # Close admission before propagating an interrupt to the owner.
            if not self.status.state.terminal:
                self._run.preparation_failed(now_ns)
            if not isinstance(exc, Exception):
                raise
            return self.status
        self._remaining -= step.spec.cost
        self._run.dispatch(handler, now_ns=now_ns)
        return self._after_dispatch(now_ns)

    def _after_dispatch(self, now_ns: int) -> RunEvent:
        event = self.status
        if event.state is RunState.RUNNING and event.succeeded == self._plan.max_actions:
            return self._run.complete(now_ns)
        return event

    @property
    def statistics(self) -> RunStatistics:
        return RunStatistics(
            self.status, self._run.dropped, self.skipped, self.remaining_budget
        )
