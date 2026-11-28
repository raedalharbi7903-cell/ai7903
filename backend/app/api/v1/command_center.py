"""Trusted entry point for the original founder-only Command Center."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

router = APIRouter(
    prefix="/founder/command-center",
    tags=["founder-command-center"],
    dependencies=[Depends(private_history_response)],
)


class FounderAccess(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    assurance: Literal["configured_founder_mfa"] = "configured_founder_mfa"


@router.get("/access", response_model=FounderAccess)
def access(
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> FounderAccess:
    return FounderAccess()
