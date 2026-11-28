"""Versioned, bounded manual proposal and founder decision contracts."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.schemas.history import HistoryCursor, HistoryQuery

ProposalStatus = Literal["pending", "approved", "rejected"]
Outcome = Literal["approved", "rejected"]


def _plain(value: str, *, multiline: bool = False) -> str:
    if not value.strip() or any(
        0xD800 <= ord(character) <= 0xDFFF
        or (ord(character) < 32 and not (multiline and character in "\r\n\t"))
        for character in value
    ):
        raise ValueError("Proposal fields must be nonblank plain text")
    return value


class GovernanceContract(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class ProposalInput(GovernanceContract):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=4000)
    risk_classification: str = Field(min_length=1, max_length=80)

    @field_validator("title", "risk_classification")
    @classmethod
    def single_line(cls, value: str) -> str:
        return _plain(value)

    @field_validator("summary")
    @classmethod
    def multi_line(cls, value: str) -> str:
        return _plain(value, multiline=True)


class DecisionInput(GovernanceContract):
    outcome: Outcome
    rationale: str = Field(min_length=1, max_length=4000)

    @field_validator("rationale")
    @classmethod
    def rationale_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class ProposalQuery(HistoryQuery):
    status: ProposalStatus | None = None


class Proposal(GovernanceContract):
    id: UUID
    title: str
    summary: str
    risk_classification: str
    status: ProposalStatus
    created_at: AwareDatetime
    expires_at: AwareDatetime
    decided_at: AwareDatetime | None
    rationale: str | None


class ProposalPage(GovernanceContract):
    contract_version: Literal["1.0"] = "1.0"
    items: list[Proposal]
    next_cursor: HistoryCursor | None
