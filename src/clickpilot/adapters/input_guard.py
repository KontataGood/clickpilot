"""Single-owner rehearsal for symbolic operations. Symbolic resources, no OS transport."""

from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True, slots=True, kw_only=True)
class Admission:
    emergency_registered: bool
    permitted: bool
    unlocked: bool
    focused: bool
    geometry_current: bool
    available: bool

    def allows(self) -> bool:
        return all(value is True for value in (
            self.emergency_registered, self.permitted, self.unlocked,
            self.focused, self.geometry_current, self.available,
        ))


class GuardError(RuntimeError):
    """Admission or delivery failed. Never replay the operation."""


class CleanupRequired(GuardError):
    """Resource state is uncertain. Block subsequent runs on this guard."""


class GuardSession:
    """Shared by targets on one sequential owner. Never rearmed implicitly."""

    def __init__(self) -> None:
        self._blocked = False
        self._busy = False
        self._admission = Lock()
        self._closed = False

    @property
    def blocked(self) -> bool:
        return self._blocked

    def stop(self) -> None:
        """Only this operation may be called from the external stop thread."""
        with self._admission:
            self._closed = True

    @property
    def _stopped(self) -> bool:
        with self._admission:
            return self._closed

    def ensure_open(self) -> None:
        if self._blocked:
            raise CleanupRequired("Recovery required")
        if self._busy or self._stopped:
            raise GuardError("Admission closed")


class InputGuard:
    """Retain across runs. Check each acquisition, always unwind confirmed ones."""

    def __init__(self, check: Callable[[str], Admission], change: Callable[[str, bool], int],
                 *, session: GuardSession | None = None) -> None:
        self._check = check
        self._change = change
        self._session = GuardSession() if session is None else session

    @property
    def blocked(self) -> bool:
        return self._session.blocked

    def stop(self) -> None:
        self._session.stop()

    def _transfer(self, resource: str, down: bool) -> int:
        try:
            count = self._change(resource, down)
        except BaseException:
            self._session._blocked = True
            raise
        if type(count) is not int or count not in (0, 1):
            self._session._blocked = True
            raise CleanupRequired("Unknown delivery state")
        return count

    def perform(self, resources: tuple[str, ...]) -> None:
        self._session.ensure_open()
        if (type(resources) is not tuple or not resources
                or any(type(r) is not str or not r for r in resources)
                or len(set(resources)) != len(resources)):
            raise ValueError("Expected distinct symbolic resources")

        owned: list[str] = []
        self._session._busy = True
        try:
            for resource in resources:
                if self._session._stopped:
                    raise GuardError("Stopped")
                state = self._check(resource)
                if type(state) is not Admission or not state.allows() or self._session._stopped:
                    raise GuardError("Admission denied")
                if not self._transfer(resource, True):
                    raise GuardError("Acquisition refused")
                owned.append(resource)
        except BaseException:
            self.stop()
            raise
        finally:
            try:
                self._release(owned)
            finally:
                self._session._busy = False

    def _release(self, owned: list[str]) -> None:
        failure = None
        for resource in reversed(owned):
            try:
                if not self._transfer(resource, False):
                    raise CleanupRequired("Release refused")
            except BaseException as exc:
                self._session._blocked = True
                if failure is None or not isinstance(exc, Exception):
                    failure = exc
        if failure is not None:
            if not isinstance(failure, Exception):
                raise failure
            raise CleanupRequired("Release incomplete") from failure
