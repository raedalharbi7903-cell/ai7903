"""Founder-only engineering availability, not a production readiness claim."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.dependencies.factories import DatabaseSession
from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession


class EngineeringStatus(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    api: Literal["reachable"] = "reachable"
    database: Literal["reachable", "unavailable"]


FounderIdentity = Annotated[VerifiedSession, Depends(require_founder_session)]
router = APIRouter(
    prefix="/founder/engineering",
    tags=["founder-engineering"],
    dependencies=[Depends(private_history_response)],
)


@router.get("/status", response_model=EngineeringStatus)
def engineering_status(
    _founder: FounderIdentity, session: DatabaseSession
) -> EngineeringStatus:
    try:
        reachable = session.scalar(text("SELECT 1")) == 1
    except SQLAlchemyError:
        reachable = False
    return EngineeringStatus(database="reachable" if reachable else "unavailable")
