from concurrent.futures import ThreadPoolExecutor

from app.core.latency_activity import LatencyActivity
from app.core.product_activity import ProductActivity
from app.core.request_telemetry import RequestTelemetry


def event(path, *, method="GET", status=200, duration=10.0):
    return RequestTelemetry("synthetic-id", method, path, status, duration, None)


def test_exact_feature_classification_never_counts_rejected_or_founder_requests():
    store = ProductActivity("/api/v42")
    for recorded in (
        event("/api/v42/history/{identifier}"),
        event("/api/v42/history/private"),
        event("/api/v42/history", status=401),
        event("/api/v42/founder/support/tickets"),
        event("/api/v1/history"),
        event("/api/v42/analysis", method="POST"),
    ):
        store.record(recorded)
    assert store.snapshot() == {
        "demo_analysis": 1,
        "saved_analysis": 1,
        "watchlist": 0,
        "subscription": 0,
        "support": 0,
    }


def test_latency_boundaries_handle_concurrency_without_retaining_raw_events():
    store = LatencyActivity()
    samples = [0, 10, 10.01, 50, 100, 250, 500, 1000, 1000.01]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(
            pool.map(
                lambda ms: store.record(event("/health", duration=ms)), samples * 8
            )
        )
    store.record(event("/health", status=None))
    store.record(event("/health", duration=float("nan")))
    store.record(event("/health", duration=-1))
    assert store.snapshot() == (16, 16, 8, 8, 8, 8, 8)
