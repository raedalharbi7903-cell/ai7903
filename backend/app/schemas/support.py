"""Bounded plain-text support contracts; no AI, attachments or outcome promises."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.schemas.history import HistoryCursor, HistoryQuery


def _plain_text(value: str, *, multiline: bool) -> str:
    if not value.strip() or any(
        0xD800 <= ord(character) <= 0xDFFF
        or (ord(character) < 32 and not (multiline and character in "\r\n\t"))
        for character in value
    ):
        raise ValueError("Support text must be nonblank valid plain text")
    # HTML/XML characters are stored as ordinary text, not executed or rewritten.
    return value


class SupportContract(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class SupportMessageInput(SupportContract):
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def plain_body(cls, value: str) -> str:
        return _plain_text(value, multiline=True)


class SupportTicketCreate(SupportMessageInput):
    subject: str = Field(min_length=1, max_length=160)

    @field_validator("subject")
    @classmethod
    def plain_subject(cls, value: str) -> str:
        return _plain_text(value, multiline=False)


class SupportStatusInput(SupportContract):
    status: Literal["open", "closed"]


class SupportQuery(HistoryQuery):
    """Bounded newest-first (created_at, id) cursor for tickets or messages."""


class SupportTicketItem(SupportContract):
    id: UUID
    subject: str
    status: Literal["open", "closed"]
    created_at: AwareDatetime
    updated_at: AwareDatetime
    expires_at: AwareDatetime


class SupportMessage(SupportContract):
    id: UUID
    ticket_id: UUID
    author: Literal["customer", "founder"]
    body: str
    created_at: AwareDatetime


class SupportTicketPage(SupportContract):
    contract_version: Literal["1.0"] = "1.0"
    items: list[SupportTicketItem]
    next_cursor: HistoryCursor | None = None


class SupportTicketDetail(SupportContract):
    contract_version: Literal["1.0"] = "1.0"
    ticket: SupportTicketItem
    messages: list[SupportMessage]
    next_cursor: HistoryCursor | None = None
