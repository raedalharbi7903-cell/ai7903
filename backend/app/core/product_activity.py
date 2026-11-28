"""Coarse feature usage, without users, journeys, bodies or path parameters."""

from threading import Lock
from typing import Literal

from app.core.request_telemetry import RequestTelemetry

type Feature = Literal[
    "demo_analysis", "saved_analysis", "watchlist", "subscription", "support"
]

_ACTIONS: dict[tuple[str, str], Feature] = {
    ("POST", "/analysis"): "demo_analysis",
    ("GET", "/history"): "saved_analysis",
    ("GET", "/history/{identifier}"): "saved_analysis",
    ("POST", "/history"): "saved_analysis",
    ("GET", "/watchlist"): "watchlist",
    ("POST", "/watchlist"): "watchlist",
    ("GET", "/billing/subscription"): "subscription",
    ("GET", "/billing/history"): "subscription",
    ("POST", "/billing/subscription/cancel"): "subscription",
    ("GET", "/support/tickets"): "support",
    ("POST", "/support/tickets"): "support",
    ("GET", "/support/tickets/{identifier}"): "support",
    ("POST", "/support/tickets/{identifier}/messages"): "support",
}
_FEATURES = tuple(dict.fromkeys(_ACTIONS.values()))


class ProductActivity:
    def __init__(self, prefix: str) -> None:
        self._routes = {
            (method, prefix + path): key for (method, path), key in _ACTIONS.items()
        }
        self._counts = dict.fromkeys(_FEATURES, 0)
        self._lock = Lock()

    def record(self, event: RequestTelemetry) -> None:
        if event.status is None or not 200 <= event.status < 300:
            return
        feature = self._routes.get((event.method, event.route_template))
        if feature is not None:
            with self._lock:
                self._counts[feature] += 1

    def snapshot(self) -> dict[Feature, int]:
        with self._lock:
            return self._counts.copy()
