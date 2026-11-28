"""Minimal session view; no identity claims, credentials or account mutations."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel

from app.dependencies.history import CustomerIdentity, private_history_response


class AccountSession(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    email_verified: Literal[True] = True
    expires_at: AwareDatetime


router = APIRouter(
    prefix="/account",
    tags=["account"],
    dependencies=[Depends(private_history_response)],
)


@router.get("/session", response_model=AccountSession)
def read_account_session(identity: CustomerIdentity) -> AccountSession:
    return AccountSession(expires_at=identity.expires_at)
