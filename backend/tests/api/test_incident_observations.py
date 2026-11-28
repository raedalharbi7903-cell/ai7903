from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from fastapi import Request
from fastapi.testclient import TestClient

from app.config.settings import get_settings
from app.core.exceptions import APIError
from app.core.incident_observations import RETAINED_LIMIT, IncidentObservations
from app.core.request_telemetry import RequestTelemetry
from app.main import create_app
from app.security.dependencies import get_session_verifier
from app.security.identity import VerifiedSession

PATH = "/api/v1/founder/mission-control/incident-observations"


def test_instance_incident_snapshots_are_bounded_and_detached() -> None:
    store = IncidentObservations()

    def record(status: int | None, route: str = "/test") -> None:
        store.record(
            RequestTelemetry("private-request", "GET", route, status, 1.0, "private")
        )

    for status in (None, 200, 404, 499, 600):
        record(status)
    assert store.snapshot().observations == ()
    for index in range(RETAINED_LIMIT + 2):
        record(500 + index)
    snapshot = store.snapshot()
    assert snapshot.evicted_count == 2
    assert [row.status for row in snapshot.observations] == list(
        range(500 + RETAINED_LIMIT + 1, 501, -1)
    )
    assert all(row.observed_at.tzinfo is UTC for row in snapshot.observations)
    record(503)
    assert snapshot.evicted_count == 2
    assert store.snapshot().evicted_count == 3
    assert IncidentObservations().snapshot().observations == ()


def test_concurrent_5xx_ingestion_keeps_exact_eviction_count() -> None:
    store = IncidentObservations()
    event = RequestTelemetry("private", "GET", "/test", 500, 1.0, None)
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(store.record, [event] * (RETAINED_LIMIT * 3)))
    snapshot = store.snapshot()
    assert len(snapshot.observations) == RETAINED_LIMIT
    assert snapshot.evicted_count == RETAINED_LIMIT * 2


def test_founder_reads_real_http_5xx_evidence_without_customer_payload() -> None:
    app = create_app()

    @app.get("/synthetic-operational-probe/{identifier}")
    def error_probe(identifier: str) -> None:
        raise APIError(503, "synthetic_unavailable", "Synthetic service failure")

    class Verifier:
        async def verify(self, request: Request) -> VerifiedSession:
            return VerifiedSession(
                issuer="synthetic",
                subject="founder",
                email_verified=True,
                mfa_verified=request.headers.get("Authorization") == "synthetic-mfa",
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )

    settings = get_settings().model_copy(
        update={
            "founder_identity_issuer": "synthetic",
            "founder_identity_subject": "founder",
        }
    )
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        assert client.get(PATH, headers={"X-MFA": "true"}).status_code == 401
        app.dependency_overrides[get_session_verifier] = Verifier
        assert client.get(PATH, headers={"X-MFA": "true"}).status_code == 403
        assert client.get("/health").status_code == 200
        assert client.get("/missing").status_code == 404
        assert (
            client.get(
                "/synthetic-operational-probe/private-identifier?x=private-query"
            ).status_code
            == 503
        )
        response = client.get(PATH, headers={"Authorization": "synthetic-mfa"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        result = response.json()
        assert set(result) == {
            "contract_version",
            "scope",
            "interpretation",
            "retained_limit",
            "evicted_count",
            "observations",
        }
        assert result["contract_version"] == "1.0"
        assert result["scope"] == "application_instance_http_5xx"
        assert result["interpretation"] == "observations_not_confirmed_incidents"
        assert result["retained_limit"] == RETAINED_LIMIT
        assert result["evicted_count"] == 0
        assert len(result["observations"]) == 1
        observation = result["observations"][0]
        assert set(observation) == {"observed_at", "method", "route_template", "status"}
        assert (
            datetime.fromisoformat(observation["observed_at"]).utcoffset()
            == timedelta()
        )
        assert observation["method"] == "GET"
        assert (
            observation["route_template"] == "/synthetic-operational-probe/{identifier}"
        )
        assert observation["status"] == 503
        assert "private-identifier" not in response.text
        assert "private-query" not in response.text
        assert "Synthetic service failure" not in response.text
