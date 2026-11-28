"""Founder-only tracking of work; no handler can execute a tracked action."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.core.exceptions import APIError
from app.dependencies.factories import DatabaseSession
from app.dependencies.governance import (
    Configuration,
    FounderIdentity,
    Policy,
    require_governance_write,
)
from app.dependencies.history import private_history_response
from app.schemas.governance_action import (
    GovernanceAction,
    GovernanceActionInput,
    GovernanceActionPage,
    GovernanceActionResolution,
)
from app.schemas.history import HistoryQuery
from app.security.request_body import bounded_request_body, strict_json_model
from app.services.governance import GovernancePolicy
from app.services.governance_action import GovernanceActionService
from app.services.history_mutations import AuditPolicy

router = APIRouter(
    prefix="/founder/decisions/proposals/{proposal_id}/actions",
    tags=["founder-governance"],
    dependencies=[Depends(private_history_response)],
)


def _action_policy(policy: Policy, settings: Configuration) -> GovernancePolicy:
    if not settings.governance_actions_enabled:
        raise APIError(
            503, "governance_actions_unavailable", "Action tracking unavailable"
        )
    return policy


ActionPolicy = Annotated[GovernancePolicy, Depends(_action_policy)]


def _write_policy(
    policy: ActionPolicy, settings: Configuration, request: Request
) -> tuple[GovernancePolicy, AuditPolicy]:
    return require_governance_write(policy, settings, request)


WritePolicy = Annotated[tuple[GovernancePolicy, AuditPolicy], Depends(_write_policy)]


async def _body[T: BaseModel](request: Request, model: type[T]) -> T:
    payload = await bounded_request_body(
        request,
        limit=64 * 1024,
        code_prefix="governance_action_request",
        label="governance action request",
    )
    return strict_json_model(payload, model)


async def action_body(_policy: WritePolicy, request: Request) -> GovernanceActionInput:
    return await _body(request, GovernanceActionInput)


async def resolution_body(
    _policy: WritePolicy, request: Request
) -> GovernanceActionResolution:
    return await _body(request, GovernanceActionResolution)


NewAction = Annotated[GovernanceActionInput, Depends(action_body)]
NewResolution = Annotated[GovernanceActionResolution, Depends(resolution_body)]


def _service(
    db: Session,
    settings: Settings,
    policy: GovernancePolicy,
    audit_policy: AuditPolicy | None = None,
) -> GovernanceActionService:
    return GovernanceActionService(
        db,
        policy=policy,
        audit_policy=audit_policy,
        founder_issuer=settings.founder_identity_issuer,
        founder_subject=settings.founder_identity_subject,
    )


def read(
    policy: ActionPolicy, settings: Configuration, db: DatabaseSession
) -> GovernanceActionService:
    return _service(db, settings, policy)


def create(
    _payload: NewAction,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> GovernanceActionService:
    return _service(db, settings, *policy)


def resolve(
    _payload: NewResolution,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> GovernanceActionService:
    return _service(db, settings, *policy)


def _schema(model: type[BaseModel]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


@router.get("", response_model=GovernanceActionPage)
def list_actions(
    proposal_id: UUID,
    identity: FounderIdentity,
    query: Annotated[HistoryQuery, Query()],
    service: Annotated[GovernanceActionService, Depends(read)],
) -> GovernanceActionPage:
    return service.page(identity, proposal_id, query)


@router.post(
    "",
    response_model=GovernanceAction,
    status_code=201,
    openapi_extra=_schema(GovernanceActionInput),
)
def create_action(
    proposal_id: UUID,
    identity: FounderIdentity,
    payload: NewAction,
    service: Annotated[GovernanceActionService, Depends(create)],
) -> GovernanceAction:
    return service.create(identity, proposal_id, payload)


@router.post(
    "/{action_id}/resolution",
    response_model=GovernanceAction,
    openapi_extra=_schema(GovernanceActionResolution),
)
def resolve_action(
    proposal_id: UUID,
    action_id: UUID,
    identity: FounderIdentity,
    payload: NewResolution,
    service: Annotated[GovernanceActionService, Depends(resolve)],
) -> GovernanceAction:
    return service.resolve(identity, proposal_id, action_id, payload)
