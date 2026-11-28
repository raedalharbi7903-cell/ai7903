"""Founder overview based only on actual operational and governance evidence."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.http_activity import HttpActivitySnapshot
from app.dependencies.governance import FounderIdentity, get_governance
from app.dependencies.history import private_history_response
from app.schemas.governance import ProposalQuery
from app.services.governance import GovernanceService

router = APIRouter(
    prefix="/founder/executive-overview",
    tags=["founder-executive-overview"],
    dependencies=[Depends(private_history_response)],
)


class PendingDecision(BaseModel):
    id: UUID
    title: str
    risk_classification: str


class ExecutiveOverview(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    activity_scope: Literal["application_instance"] = "application_instance"
    http: HttpActivitySnapshot
    pending_decisions: list[PendingDecision]
    more_pending: bool
    commercial_metrics: Literal["unverified"] = "unverified"


@router.get("", response_model=ExecutiveOverview)
def executive_overview(
    request: Request,
    founder: FounderIdentity,
    service: Annotated[GovernanceService, Depends(get_governance)],
) -> ExecutiveOverview:
    page = service.page(founder, ProposalQuery(limit=5, status="pending"))
    return ExecutiveOverview(
        http=request.app.state.http_activity.snapshot(),
        pending_decisions=[
            PendingDecision(
                id=proposal.id,
                title=proposal.title,
                risk_classification=proposal.risk_classification,
            )
            for proposal in page.items
        ],
        more_pending=page.next_cursor is not None,
    )
