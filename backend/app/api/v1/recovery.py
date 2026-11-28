"""Historical disposable CI evidence, never a live backup status check."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

RECEIPT_PATH = (
    Path(__file__).resolve().parents[2]
    / "operational_evidence"
    / "disposable_recovery.json"
)
MAX_RECEIPT_BYTES = 4096


class RecoveryReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    scope: Literal["disposable_postgresql_ci"]
    source_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    workflow_run: int = Field(gt=0, le=2**53 - 1)
    workflow_job: int = Field(gt=0, le=2**53 - 1)
    completed_at: AwareDatetime
    integration_tests_passed: int = Field(gt=0, le=2**53 - 1)
    backup_restore: Literal["pass"]
    migration_restore: Literal["pass"]


class RecoveryStatus(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    production_backup_health: Literal["unverified"] = "unverified"
    receipt: RecoveryReceipt | None


def read_receipt() -> RecoveryReceipt | None:
    try:
        with RECEIPT_PATH.open("rb") as receipt:
            payload = receipt.read(MAX_RECEIPT_BYTES + 1)
        if len(payload) > MAX_RECEIPT_BYTES:
            return None
        return RecoveryReceipt.model_validate_json(payload)
    except (OSError, ValidationError):
        return None


router = APIRouter(
    prefix="/founder/mission-control",
    tags=["founder-mission-control"],
    dependencies=[Depends(private_history_response)],
)


@router.get("/recovery", response_model=RecoveryStatus)
def recovery_status(
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> RecoveryStatus:
    return RecoveryStatus(receipt=read_receipt())
