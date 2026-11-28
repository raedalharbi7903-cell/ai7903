"""Separate demo analysis validation counts from HTTP operational health."""

from threading import Lock

from app.analysis.models import ValidationStatus


class AnalysisActivity:
    def __init__(self) -> None:
        self._lock = Lock()
        self._counts = dict.fromkeys(ValidationStatus, 0)

    def record(self, validation: ValidationStatus) -> None:
        with self._lock:
            self._counts[validation] += 1

    def snapshot(self) -> dict[ValidationStatus, int]:
        with self._lock:
            return self._counts.copy()
