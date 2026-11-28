from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.repositories.audit import AuditRepository
from tests.api import test_governance as governance_fixtures
from tests.api.test_governance import FOUNDER, INPUT, PATH, WRITE

governance = governance_fixtures.governance

ACTION = {"title": "متابعة اصطناعية", "details": "PRIVATE_ACTION_DETAILS"}
RESOLUTION = {"outcome": "completed", "rationale": "PRIVATE_ACTION_RATIONALE"}


@pytest.fixture
def tracker(governance):
    client, opens, engine, settings = governance
    settings["value"] = settings["value"].model_copy(
        update={"governance_actions_enabled": True}
    )
    return client, opens, engine, settings


def _proposal(client, *, approve=True):
    response = client.post(PATH, headers=WRITE, json=INPUT)
    assert response.status_code == 201
    item = response.json()
    path = f"{PATH}/{item['id']}"
    if approve:
        decision = client.post(
            f"{path}/decision",
            headers=WRITE,
            json={"outcome": "approved", "rationale": "Synthetic recorded approval"},
        )
        assert decision.status_code == 200
    return item, f"{path}/actions"


def test_always_checks_mfa_switch_origin_and_strict_body_before_db(tracker):
    client, opens, _, settings = tracker
    unknown = f"{PATH}/00000000-0000-4000-8000-000000000001/actions"
    assert (
        client.get(unknown, headers={"X-MFA": "true", "X-Role": "founder"}).status_code
        == 401
    )
    assert (
        client.get(
            unknown, headers={"Authorization": "Bearer synthetic-no-mfa"}
        ).status_code
        == 403
    )
    assert client.post(unknown, headers=FOUNDER, json=ACTION).status_code == 403
    assert (
        client.post(
            unknown, headers=WRITE, json={**ACTION, "execute": True}
        ).status_code
        == 422
    )
    settings["value"] = settings["value"].model_copy(
        update={"governance_actions_enabled": False}
    )
    response = client.get(unknown, headers=FOUNDER)
    assert response.status_code == 503
    assert response.headers["cache-control"] == "private, no-store"
    assert not opens


def test_approved_proposal_records_manual_action_once_with_audit_and_retention(tracker):
    client, _, engine, _ = tracker
    _, pending = _proposal(client, approve=False)
    assert client.post(pending, headers=WRITE, json=ACTION).status_code == 409
    proposal, actions = _proposal(client)
    assert client.get(actions, headers=FOUNDER).json()["items"] == []
    response = client.post(actions, headers=WRITE, json=ACTION)
    assert response.status_code == 201
    record = response.json()
    assert record["proposal_id"] == proposal["id"]
    assert datetime.fromisoformat(record["expires_at"]) <= datetime.fromisoformat(
        proposal["expires_at"]
    )
    assert record["outcome"] is None
    endpoint = f"{actions}/{record['id']}/resolution"
    _, alternate = _proposal(client)
    assert (
        client.post(
            f"{alternate}/{record['id']}/resolution", headers=WRITE, json=RESOLUTION
        ).status_code
        == 404
    )
    resolved = client.post(endpoint, headers=WRITE, json=RESOLUTION)
    assert resolved.status_code == 200
    assert resolved.json()["outcome"] == "completed"
    assert resolved.json()["expires_at"] == record["expires_at"]
    assert client.post(endpoint, headers=WRITE, json=RESOLUTION).status_code == 409
    assert client.get(actions, headers=FOUNDER).json()["items"] == [resolved.json()]
    with Session(engine) as session:
        audits = list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.resource_id == record["id"])
            )
        )
        assert {audit.action for audit in audits} == {
            "governance_action_recorded",
            "governance_action_resolved",
        }
        assert all("PRIVATE_" not in str(vars(audit)) for audit in audits)


def test_resolution_audit_failure_rolls_back(tracker, monkeypatch):
    client, _, _, _ = tracker
    _, actions = _proposal(client)
    record = client.post(actions, headers=WRITE, json=ACTION).json()
    endpoint = f"{actions}/{record['id']}/resolution"

    def fail(*_args):
        raise RuntimeError("PRIVATE_BACKEND_ERROR")

    monkeypatch.setattr(AuditRepository, "append", fail)
    response = client.post(endpoint, headers=WRITE, json=RESOLUTION)
    assert response.status_code == 500
    assert "PRIVATE_BACKEND_ERROR" not in response.text
    assert client.get(actions, headers=FOUNDER).json()["items"] == [record]
