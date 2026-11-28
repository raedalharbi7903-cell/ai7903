from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.latency_activity import UPPER_BOUNDS_MS
from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

router = APIRouter(
    prefix="/founder/mission-control",
    tags=["founder-mission-control"],
    dependencies=[Depends(private_history_response)],
)


class LatencyResponse(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    scope: Literal["instance_http_middleware_duration"] = (
        "instance_http_middleware_duration"
    )
    upper_bounds_ms: tuple[int, ...] = UPPER_BOUNDS_MS
    bucket_counts: tuple[int, ...]


@router.get("/latency", response_model=LatencyResponse)
def latency(
    request: Request,
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> LatencyResponse:
    return LatencyResponse(bucket_counts=request.app.state.latency_activity.snapshot())
