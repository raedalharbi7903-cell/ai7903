"""Constant-space request counters scoped to one application instance."""

from dataclasses import dataclass
from threading import Lock

from app.core.request_telemetry import RequestTelemetry, log_request


@dataclass(frozen=True)
class HttpActivitySnapshot:
    responses_2xx: int
    responses_4xx: int
    responses_5xx: int
    other_responses: int
    no_status: int


class HttpActivity:
    def __init__(self) -> None:
        self._lock = Lock()
        self._counts = [0] * 5

    def record(self, event: RequestTelemetry) -> None:
        status = event.status
        if status is None:
            index = 4
        else:
            index = {2: 0, 4: 1, 5: 2}.get(status // 100, 3)
        with self._lock:
            self._counts[index] += 1
        log_request(event)

    def snapshot(self) -> HttpActivitySnapshot:
        with self._lock:
            return HttpActivitySnapshot(*self._counts)
