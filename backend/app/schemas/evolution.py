from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator

from app.schemas.governance import GovernanceContract, _plain
from app.schemas.history import HistoryCursor

EvidenceKind = Literal["synthetic_replay", "disposable_recovery"]
EvaluationOutcome = Literal["supported", "inconclusive", "not_supported"]


class EvidenceReference(GovernanceContract):
    evidence: EvidenceKind
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvidenceCatalogue(GovernanceContract):
    contract_version: Literal["1.0"] = "1.0"
    items: list[EvidenceReference]


class EvolutionProposalInput(GovernanceContract):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=4000)
    evidence: EvidenceKind

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _plain(value)

    @field_validator("summary")
    @classmethod
    def summary_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class EvolutionEvaluationInput(GovernanceContract):
    outcome: EvaluationOutcome
    rationale: str = Field(min_length=1, max_length=4000)

    @field_validator("rationale")
    @classmethod
    def rationale_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class EvolutionProposal(EvidenceReference):
    id: UUID
    title: str
    summary: str
    created_at: AwareDatetime
    expires_at: AwareDatetime
    outcome: EvaluationOutcome | None
    rationale: str | None
    evaluated_at: AwareDatetime | None


class EvolutionPage(GovernanceContract):
    contract_version: Literal["1.0"] = "1.0"
    items: list[EvolutionProposal]
    next_cursor: HistoryCursor | None
