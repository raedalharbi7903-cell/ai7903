"""Bounded, instance-local 5xx evidence; never an incident declaration."""

from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock

from app.core.request_telemetry import (
    HTTP_METHODS,
    MAX_ROUTE_TEMPLATE_LENGTH,
    RequestTelemetry,
)

RETAINED_LIMIT = 20


@dataclass(frozen=True, slots=True)
class IncidentObservation:
    observed_at: datetime
    method: str
    route_template: str
    status: int


@dataclass(frozen=True, slots=True)
class IncidentObservationSnapshot:
    evicted_count: int
    observations: tuple[IncidentObservation, ...]


class IncidentObservations:
    """Hold sanitized response signals until eviction or instance restart."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._observations: deque[IncidentObservation] = deque(maxlen=RETAINED_LIMIT)
        self._evicted_count = 0

    def record(self, event: RequestTelemetry) -> None:
        status = event.status
        if type(status) is not int or not 500 <= status <= 599:
            return
        method = event.method if event.method in HTTP_METHODS else "OTHER"
        route = event.route_template
        if len(route) > MAX_ROUTE_TEMPLATE_LENGTH:
            route = "<template-unavailable>"
        with self._lock:
            if len(self._observations) == RETAINED_LIMIT:
                self._evicted_count += 1
            self._observations.append(
                IncidentObservation(datetime.now(UTC), method, route, status)
            )

    def snapshot(self) -> IncidentObservationSnapshot:
        with self._lock:
            return IncidentObservationSnapshot(
                self._evicted_count, tuple(reversed(self._observations))
            )
