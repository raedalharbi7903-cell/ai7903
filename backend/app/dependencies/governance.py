"""Founder and approved purpose gates precede any private data access."""

from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.core.exceptions import APIError
from app.dependencies.factories import DatabaseSession
from app.schemas.governance import DecisionInput, ProposalInput
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession
from app.security.origin import require_exact_origin
from app.security.request_body import bounded_request_body, strict_json_model
from app.services.governance import GovernancePolicy, GovernanceService
from app.services.history_mutations import AuditPolicy

MAX_GOVERNANCE_BODY_BYTES = 64 * 1024
FounderIdentity = Annotated[VerifiedSession, Depends(require_founder_session)]
Configuration = Annotated[Settings, Depends(get_settings)]


def require_governance_policy(
    _identity: FounderIdentity, settings: Configuration
) -> GovernancePolicy:
    if (
        not settings.governance_enabled
        or settings.governance_retention_seconds is None
        or settings.governance_policy_reference is None
    ):
        raise APIError(503, "governance_unavailable", "Governance is unavailable")
    return GovernancePolicy(
        retention_seconds=settings.governance_retention_seconds,
        approval_reference=settings.governance_policy_reference,
    )


Policy = Annotated[GovernancePolicy, Depends(require_governance_policy)]


def require_governance_write(
    policy: Policy, settings: Configuration, request: Request
) -> tuple[GovernancePolicy, AuditPolicy]:
    if (
        settings.governance_allowed_origin is None
        or settings.governance_audit_retention_seconds is None
        or settings.governance_audit_policy_reference is None
    ):
        raise APIError(
            503, "governance_write_unavailable", "Governance writing unavailable"
        )
    require_exact_origin(
        request, settings.governance_allowed_origin, "governance_origin_rejected"
    )
    return policy, AuditPolicy(
        retention_seconds=settings.governance_audit_retention_seconds,
        approval_reference=settings.governance_audit_policy_reference,
    )


WritePolicy = Annotated[
    tuple[GovernancePolicy, AuditPolicy], Depends(require_governance_write)
]


async def _body[T: BaseModel](request: Request, model: type[T]) -> T:
    payload = await bounded_request_body(
        request,
        limit=MAX_GOVERNANCE_BODY_BYTES,
        code_prefix="governance_request",
        label="governance request",
    )
    return strict_json_model(payload, model)


async def proposal_body(_policy: WritePolicy, request: Request) -> ProposalInput:
    return await _body(request, ProposalInput)


async def decision_body(_policy: WritePolicy, request: Request) -> DecisionInput:
    return await _body(request, DecisionInput)


NewProposal = Annotated[ProposalInput, Depends(proposal_body)]
NewDecision = Annotated[DecisionInput, Depends(decision_body)]


def _service(
    session: Session,
    settings: Settings,
    policy: GovernancePolicy,
    audit_policy: AuditPolicy | None = None,
) -> GovernanceService:
    return GovernanceService(
        session,
        policy=policy,
        audit_policy=audit_policy,
        founder_issuer=settings.founder_identity_issuer,
        founder_subject=settings.founder_identity_subject,
    )


def get_governance(
    policy: Policy, settings: Configuration, db: DatabaseSession
) -> GovernanceService:
    return _service(db, settings, policy)


def get_proposal_writer(
    _body: NewProposal,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> GovernanceService:
    return _service(db, settings, *policy)


def get_decision_writer(
    _body: NewDecision,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> GovernanceService:
    return _service(db, settings, *policy)
