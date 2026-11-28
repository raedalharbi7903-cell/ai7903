"""Bounded, manually authored meeting content."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.history import HistoryCursor, HistoryHeader

MAX_DECISIONS = 20


def _plain(value: str, *, multiline: bool = False) -> str:
    if not value.strip() or any(
        0xD800 <= ord(character) <= 0xDFFF
        or (ord(character) < 32 and not (multiline and character in "\r\n\t"))
        for character in value
    ):
        raise ValueError("Meeting fields must be nonblank plain text")
    return value


class BoardInput(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class MeetingInput(BoardInput):
    title: str = Field(min_length=1, max_length=160)
    agenda: str = Field(min_length=1, max_length=4000)

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _plain(value)

    @field_validator("agenda")
    @classmethod
    def agenda_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class MinutesInput(BoardInput):
    minutes: str = Field(min_length=1, max_length=8000)

    @field_validator("minutes")
    @classmethod
    def minutes_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class MeetingDecisionInput(BoardInput):
    decision: str = Field(min_length=1, max_length=2000)

    @field_validator("decision")
    @classmethod
    def decision_text(cls, value: str) -> str:
        return _plain(value, multiline=True)


class MeetingHeader(HistoryHeader):
    title: str


class Meeting(MeetingHeader):
    agenda: str
    minutes: str | None
    decisions: list[str] = Field(max_length=MAX_DECISIONS)


class MeetingPage(BaseModel):
    contract_version: Literal["1.0"] = "1.0"
    items: list[MeetingHeader]
    next_cursor: HistoryCursor | None = None
