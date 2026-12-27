"""Pure state graph and immutable event values."""

from dataclasses import dataclass
from enum import Enum


class RunState(Enum):
    VALIDATED = "validated"
    AWAITING_CONSENT = "awaiting_consent"
    RUNNING = "running"
    STOPPING = "stopping"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    FAILED = "failed"

    @property
    def terminal(self) -> bool:
        return self not in _NEXT

    def allows(self, target: "RunState") -> bool:
        return target in _NEXT.get(self, ())


_NEXT = {
    RunState.VALIDATED: (RunState.AWAITING_CONSENT,),
    RunState.AWAITING_CONSENT: (RunState.RUNNING, RunState.REJECTED),
    RunState.RUNNING: (RunState.COMPLETED, RunState.STOPPING, RunState.FAILED),
    RunState.STOPPING: (RunState.CANCELLED, RunState.FAILED),
}


@dataclass(frozen=True, slots=True)
class RunEvent:
    run_id: str
    seq: int
    at_ns: int
    state: RunState
    code: str
    attempts: int = 0
    succeeded: int = 0
    errors: int = 0
