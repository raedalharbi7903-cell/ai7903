"""Read-only source-controlled evidence; runtime never runs the evaluator."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from app.dependencies.history import private_history_response
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession

REPLAY_PATH = (
    Path(__file__).resolve().parents[2]
    / "operational_evidence"
    / "synthetic_replay.json"
)
MAX_REPLAY_BYTES = 8192
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class EvidenceModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ReplayFold(EvidenceModel):
    first_decision: AwareDatetime
    last_outcome: AwareDatetime
    primary_sha256: Digest
    validation_pass: int = Field(ge=0, le=5000)
    validation_nonpass: int = Field(ge=0, le=5000)

    @model_validator(mode="after")
    def chronological(self):
        if self.first_decision >= self.last_outcome:
            raise ValueError("Replay fold chronology is invalid")
        return self


class ReplayRun(EvidenceModel):
    window: Literal["expanding", "rolling"]
    folds: list[ReplayFold] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def nonoverlap(self):
        if any(
            a.last_outcome >= b.first_decision
            for a, b in zip(self.folds, self.folds[1:], strict=False)
        ):
            raise ValueError("Replay folds overlap")
        return self


class ReplayEvidence(EvidenceModel):
    source_sha256: Digest
    dataset_id: Literal["synthetic-research-replay"]
    content_version: Literal["benchmark-generator-v2-replay-v1"]
    scope: Literal["offline_synthetic_fixed_parameter_replay"]
    runs: list[ReplayRun] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def distinct_windows(self):
        if len({run.window for run in self.runs}) != 2:
            raise ValueError("Replay windows must be distinct")
        return self


class ReplayResponse(EvidenceModel):
    contract_version: Literal["1.0"] = "1.0"
    calibration: Literal["uncalibrated"] = "uncalibrated"
    evidence: ReplayEvidence | None


def read_evidence() -> ReplayEvidence | None:
    try:
        with REPLAY_PATH.open("rb") as stream:
            raw = stream.read(MAX_REPLAY_BYTES + 1)
        return (
            ReplayEvidence.model_validate_json(raw)
            if len(raw) <= MAX_REPLAY_BYTES
            else None
        )
    except (OSError, ValidationError):
        return None


router = APIRouter(
    prefix="/founder/research-lab",
    tags=["founder-research-lab"],
    dependencies=[Depends(private_history_response)],
)


@router.get("/replay", response_model=ReplayResponse)
def replay(
    _founder: Annotated[VerifiedSession, Depends(require_founder_session)],
) -> ReplayResponse:
    return ReplayResponse(evidence=read_evidence())
