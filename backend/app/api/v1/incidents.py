"""Read-only incident evidence behind the configured founder/MFA boundary."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.incident_observations import (
    RETAINED_LIMIT,
    IncidentObservation,
    IncidentObservations,
)
from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

router = APIRouter(
    prefix="/founder/mission-control",
    tags=["founder-mission-control"],
    dependencies=[Depends(private_history_response)],
)


class IncidentObservationResponse(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    scope: Literal["application_instance_http_5xx"] = "application_instance_http_5xx"
    interpretation: Literal["observations_not_confirmed_incidents"] = (
        "observations_not_confirmed_incidents"
    )
    retained_limit: int = RETAINED_LIMIT
    evicted_count: int
    observations: tuple[IncidentObservation, ...]


@router.get("/incident-observations", response_model=IncidentObservationResponse)
def incident_observations(
    request: Request,
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> IncidentObservationResponse:
    """Summarize observed application 5xx outcomes, not delivery or outages."""
    store: IncidentObservations = request.app.state.incident_observations
    snapshot = store.snapshot()
    return IncidentObservationResponse(
        evicted_count=snapshot.evicted_count,
        observations=snapshot.observations,
    )
