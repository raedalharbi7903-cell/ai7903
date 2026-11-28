from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.product_activity import Feature
from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

router = APIRouter(
    prefix="/founder/product-intelligence",
    tags=["founder-product-intelligence"],
    dependencies=[Depends(private_history_response)],
)


class FeatureActivityResponse(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    scope: Literal["instance_successful_api_responses"] = (
        "instance_successful_api_responses"
    )
    counts: dict[Feature, int]


@router.get("/feature-activity", response_model=FeatureActivityResponse)
def feature_activity(
    request: Request,
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> FeatureActivityResponse:
    return FeatureActivityResponse(counts=request.app.state.product_activity.snapshot())
