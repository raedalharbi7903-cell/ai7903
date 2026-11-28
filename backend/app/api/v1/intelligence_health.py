from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.analysis.models import ValidationStatus
from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

router = APIRouter(
    prefix="/founder/intelligence-health",
    tags=["founder-intelligence-health"],
    dependencies=[Depends(private_history_response)],
)


class AnalysisActivityResponse(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    scope: Literal["application_instance_demo_api"] = "application_instance_demo_api"
    calibration: Literal["uncalibrated"] = "uncalibrated"
    validation_counts: dict[ValidationStatus, int]


@router.get("/analysis-activity", response_model=AnalysisActivityResponse)
def analysis_activity(
    request: Request,
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> AnalysisActivityResponse:
    return AnalysisActivityResponse(
        validation_counts=request.app.state.analysis_activity.snapshot()
    )
