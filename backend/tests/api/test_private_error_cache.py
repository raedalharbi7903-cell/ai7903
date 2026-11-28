"""Central exception responses must retain private no-store cache boundaries."""

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import APIError
from app.main import create_app


@pytest.mark.parametrize("status", [401, 403, 404, 422, 500, 503])
def test_actual_api_error_responses_are_private_no_store_and_redacted(status):
    application = create_app()

    @application.get("/cache-boundary-validation")
    async def validate(value: int):
        return {"value": value}

    @application.get("/cache-boundary-failure")
    async def fail():
        if status == 500:
            raise RuntimeError("PRIVATE_EXCEPTION_SECRET")
        raise APIError(status, "synthetic_safe_error", "Access unavailable")

    with TestClient(application, raise_server_exceptions=False) as client:
        if status == 401:
            response = client.get("/api/v1/support/tickets")
        elif status == 404:
            response = client.get("/missing-PRIVATE_PATH_SECRET")
        elif status == 422:
            response = client.get(
                "/cache-boundary-validation?value=PRIVATE_QUERY_SECRET"
            )
        else:
            response = client.get("/cache-boundary-failure")
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    assert "error" in response.json()
    assert "PRIVATE_" not in response.text
