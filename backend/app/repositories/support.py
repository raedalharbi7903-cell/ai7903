"""Explicit customer/founder queries; authorization belongs in SupportService."""

from datetime import datetime

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from app.models.support import SupportMessageRecord, SupportTicketRecord


def _before(query: Select, model, before: tuple[datetime, str] | None) -> Select:
    if before is not None:
        stamp, identifier = before
        query = query.where(
            or_(
                model.created_at < stamp,
                and_(model.created_at == stamp, model.id < identifier),
            )
        )
    return query


class SupportRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, record: SupportTicketRecord | SupportMessageRecord) -> None:
        self._session.add(record)
        self._session.flush()

    def _ticket(self, query: Select, *, lock: bool) -> SupportTicketRecord | None:
        return self._session.scalar(query.with_for_update() if lock else query)

    def ticket(
        self, owner: str, identifier: str, now: datetime, *, lock: bool = False
    ) -> SupportTicketRecord | None:
        return self._ticket(
            select(SupportTicketRecord).where(
                SupportTicketRecord.owner_key == owner,
                SupportTicketRecord.id == identifier,
                SupportTicketRecord.expires_at > now,
            ),
            lock=lock,
        )

    def founder_ticket(
        self, identifier: str, now: datetime, *, lock: bool = False
    ) -> SupportTicketRecord | None:
        return self._ticket(
            select(SupportTicketRecord).where(
                SupportTicketRecord.id == identifier,
                SupportTicketRecord.expires_at > now,
            ),
            lock=lock,
        )

    def _page(self, query: Select, limit: int, before) -> list[SupportTicketRecord]:
        model = SupportTicketRecord
        return list(
            self._session.scalars(
                _before(query, model, before)
                .order_by(model.created_at.desc(), model.id.desc())
                .limit(limit)
            )
        )

    def page(
        self, owner: str, now: datetime, limit: int, before
    ) -> list[SupportTicketRecord]:
        return self._page(
            select(SupportTicketRecord).where(
                SupportTicketRecord.owner_key == owner,
                SupportTicketRecord.expires_at > now,
            ),
            limit,
            before,
        )

    def founder_page(
        self, now: datetime, limit: int, before
    ) -> list[SupportTicketRecord]:
        return self._page(
            select(SupportTicketRecord).where(SupportTicketRecord.expires_at > now),
            limit,
            before,
        )

    def messages(
        self, owner: str, identifier: str, now: datetime, limit: int, before
    ) -> list[SupportMessageRecord]:
        model = SupportMessageRecord
        query = (
            select(model)
            .join(
                SupportTicketRecord,
                and_(
                    SupportTicketRecord.id == model.ticket_id,
                    SupportTicketRecord.owner_key == model.owner_key,
                ),
            )
            .where(
                model.owner_key == owner,
                model.ticket_id == identifier,
                SupportTicketRecord.expires_at > now,
            )
        )
        return list(
            self._session.scalars(
                _before(query, model, before)
                .order_by(model.created_at.desc(), model.id.desc())
                .limit(limit)
            )
        )
