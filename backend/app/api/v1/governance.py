"""Founder-only register: recording a decision never performs an action."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.dependencies.governance import (
    FounderIdentity,
    NewDecision,
    NewProposal,
    get_decision_writer,
    get_governance,
    get_proposal_writer,
)
from app.dependencies.history import private_history_response
from app.schemas.governance import (
    DecisionInput,
    Proposal,
    ProposalInput,
    ProposalPage,
    ProposalQuery,
)
from app.services.governance import GovernanceService

router = APIRouter(
    prefix="/founder/decisions/proposals",
    tags=["founder-governance"],
    dependencies=[Depends(private_history_response)],
)
Reader = Annotated[GovernanceService, Depends(get_governance)]
Proposer = Annotated[GovernanceService, Depends(get_proposal_writer)]
Decider = Annotated[GovernanceService, Depends(get_decision_writer)]


def _request_body(model: type[ProposalInput] | type[DecisionInput]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


@router.get("", response_model=ProposalPage)
def proposals(
    actor: FounderIdentity, service: Reader, query: Annotated[ProposalQuery, Query()]
) -> ProposalPage:
    return service.page(actor, query)


@router.get("/{identifier}", response_model=Proposal)
def proposal(actor: FounderIdentity, service: Reader, identifier: UUID) -> Proposal:
    return service.detail(actor, identifier)


@router.post(
    "",
    response_model=Proposal,
    status_code=201,
    openapi_extra=_request_body(ProposalInput),
)
def create_proposal(
    actor: FounderIdentity, service: Proposer, payload: NewProposal
) -> Proposal:
    return service.create(actor, payload)


@router.post(
    "/{identifier}/decision",
    response_model=Proposal,
    openapi_extra=_request_body(DecisionInput),
)
def record_decision(
    actor: FounderIdentity, service: Decider, identifier: UUID, payload: NewDecision
) -> Proposal:
    return service.decide(actor, identifier, payload)
