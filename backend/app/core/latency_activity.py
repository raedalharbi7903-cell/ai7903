"""Bounded in-process distribution of observed HTTP handling durations."""

from bisect import bisect_left
from math import isfinite
from threading import Lock

from app.core.request_telemetry import RequestTelemetry

UPPER_BOUNDS_MS = (10, 50, 100, 250, 500, 1000)


class LatencyActivity:
    def __init__(self) -> None:
        self._lock = Lock()
        self._counts = [0] * (len(UPPER_BOUNDS_MS) + 1)

    def record(self, event: RequestTelemetry) -> None:
        duration = event.duration_ms
        if event.status is None or not isfinite(duration) or duration < 0:
            return
        index = bisect_left(UPPER_BOUNDS_MS, duration)
        with self._lock:
            self._counts[index] += 1

    def snapshot(self) -> tuple[int, ...]:
        with self._lock:
            return tuple(self._counts)
