"""Founder-only manual proposal and evaluation register."""

import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.recovery import read_receipt
from app.api.v1.research_replay import read_evidence
from app.config.settings import Settings
from app.core.exceptions import APIError
from app.dependencies.factories import DatabaseSession
from app.dependencies.governance import Configuration, FounderIdentity
from app.dependencies.history import private_history_response
from app.schemas.evolution import (
    EvidenceCatalogue,
    EvidenceKind,
    EvidenceReference,
    EvolutionEvaluationInput,
    EvolutionPage,
    EvolutionProposal,
    EvolutionProposalInput,
)
from app.schemas.history import HistoryQuery
from app.security.origin import require_exact_origin
from app.security.request_body import bounded_request_body, strict_json_model
from app.services.evolution import EvolutionPolicy, EvolutionService
from app.services.history_mutations import AuditPolicy

router = APIRouter(
    prefix="/founder/evolution",
    tags=["founder-evolution"],
    dependencies=[Depends(private_history_response)],
)

MAX_BODY_BYTES = 64 * 1024
EVIDENCE_KINDS: tuple[EvidenceKind, ...] = ("synthetic_replay", "disposable_recovery")


def evidence_reference(kind: EvidenceKind) -> EvidenceReference | None:
    if kind == "synthetic_replay":
        source = read_evidence()
    elif kind == "disposable_recovery":
        source = read_receipt()
    else:
        raise ValueError("Unknown evidence source")
    if source is None:
        return None
    encoded = json.dumps(
        source.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return EvidenceReference(
        evidence=kind, evidence_sha256=hashlib.sha256(encoded).hexdigest()
    )


def require_policy(
    _founder: FounderIdentity, settings: Configuration
) -> EvolutionPolicy:
    if (
        not settings.evolution_enabled
        or settings.evolution_retention_seconds is None
        or settings.evolution_policy_reference is None
    ):
        raise APIError(503, "evolution_unavailable", "Evolution is unavailable")
    return EvolutionPolicy(
        retention_seconds=settings.evolution_retention_seconds,
        approval_reference=settings.evolution_policy_reference,
    )


Policy = Annotated[EvolutionPolicy, Depends(require_policy)]


def require_write(
    policy: Policy, settings: Configuration, request: Request
) -> tuple[EvolutionPolicy, AuditPolicy]:
    if (
        settings.evolution_allowed_origin is None
        or settings.evolution_audit_retention_seconds is None
        or settings.evolution_audit_policy_reference is None
    ):
        raise APIError(
            503, "evolution_write_unavailable", "Evolution writing unavailable"
        )
    require_exact_origin(
        request, settings.evolution_allowed_origin, "evolution_origin_rejected"
    )
    return policy, AuditPolicy(
        retention_seconds=settings.evolution_audit_retention_seconds,
        approval_reference=settings.evolution_audit_policy_reference,
    )


WritePolicy = Annotated[tuple[EvolutionPolicy, AuditPolicy], Depends(require_write)]


async def _body[T: BaseModel](request: Request, model: type[T]) -> T:
    raw = await bounded_request_body(
        request,
        limit=MAX_BODY_BYTES,
        code_prefix="evolution_request",
        label="evolution request",
    )
    return strict_json_model(raw, model)


async def proposal_body(
    _policy: WritePolicy, request: Request
) -> EvolutionProposalInput:
    return await _body(request, EvolutionProposalInput)


async def evaluation_body(
    _policy: WritePolicy, request: Request
) -> EvolutionEvaluationInput:
    return await _body(request, EvolutionEvaluationInput)


NewProposal = Annotated[EvolutionProposalInput, Depends(proposal_body)]
NewEvaluation = Annotated[EvolutionEvaluationInput, Depends(evaluation_body)]


def _service(
    db: Session,
    settings: Settings,
    policy: EvolutionPolicy,
    audit_policy: AuditPolicy | None = None,
) -> EvolutionService:
    return EvolutionService(
        db,
        policy=policy,
        audit_policy=audit_policy,
        founder_issuer=settings.founder_identity_issuer,
        founder_subject=settings.founder_identity_subject,
        evidence_resolver=evidence_reference,
    )


def reader(
    policy: Policy, settings: Configuration, db: DatabaseSession
) -> EvolutionService:
    return _service(db, settings, policy)


def proposer(
    _body: NewProposal,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> EvolutionService:
    return _service(db, settings, *policy)


def evaluator(
    _body: NewEvaluation,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> EvolutionService:
    return _service(db, settings, *policy)


def _request_schema(model: type[BaseModel]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


@router.get("/evidence", response_model=EvidenceCatalogue)
def list_evidence(_policy: Policy) -> EvidenceCatalogue:
    return EvidenceCatalogue(
        items=[item for kind in EVIDENCE_KINDS if (item := evidence_reference(kind))]
    )


@router.get("/proposals", response_model=EvolutionPage)
def list_proposals(
    identity: FounderIdentity,
    query: Annotated[HistoryQuery, Query()],
    service: Annotated[EvolutionService, Depends(reader)],
) -> EvolutionPage:
    return service.page(identity, query)


@router.post(
    "/proposals",
    response_model=EvolutionProposal,
    status_code=201,
    openapi_extra=_request_schema(EvolutionProposalInput),
)
def create_proposal(
    identity: FounderIdentity,
    payload: NewProposal,
    service: Annotated[EvolutionService, Depends(proposer)],
) -> EvolutionProposal:
    return service.create(identity, payload)


@router.post(
    "/proposals/{identifier}/evaluation",
    response_model=EvolutionProposal,
    openapi_extra=_request_schema(EvolutionEvaluationInput),
)
def evaluate(
    identifier: UUID,
    identity: FounderIdentity,
    payload: NewEvaluation,
    service: Annotated[EvolutionService, Depends(evaluator)],
) -> EvolutionProposal:
    return service.evaluate(identity, identifier, payload)
