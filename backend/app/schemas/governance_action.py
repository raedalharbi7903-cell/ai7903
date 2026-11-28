from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator

from app.schemas.governance import GovernanceContract, _plain
from app.schemas.history import HistoryCursor

ActionOutcome = Literal["completed", "cancelled"]


class GovernanceActionInput(GovernanceContract):
    title: str = Field(min_length=1, max_length=160)
    details: str = Field(min_length=1, max_length=4000)

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _plain(value)

    @field_validator("details")
    @classmethod
    def details_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class GovernanceActionResolution(GovernanceContract):
    outcome: ActionOutcome
    rationale: str = Field(min_length=1, max_length=4000)

    @field_validator("rationale")
    @classmethod
    def rationale_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class GovernanceAction(GovernanceContract):
    id: UUID
    proposal_id: UUID
    title: str
    details: str
    created_at: AwareDatetime
    expires_at: AwareDatetime
    outcome: ActionOutcome | None
    rationale: str | None
    resolved_at: AwareDatetime | None


class GovernanceActionPage(GovernanceContract):
    contract_version: Literal["1.0"] = "1.0"
    items: list[GovernanceAction]
    next_cursor: HistoryCursor | None
