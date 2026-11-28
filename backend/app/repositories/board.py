from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session, load_only

from app.models.board import BoardMeetingRecord
from app.schemas.history import HistoryQuery


class BoardRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _visible(owner: str, now: datetime):
        row = BoardMeetingRecord
        return and_(row.owner_key == owner, row.expires_at > now)

    def page(self, owner: str, now: datetime, query: HistoryQuery):
        row = BoardMeetingRecord
        statement = (
            select(row)
            .options(load_only(row.id, row.title, row.created_at, row.expires_at))
            .where(self._visible(owner, now))
        )
        if query.before_created_at is not None:
            before = query.before_created_at.astimezone(UTC)
            statement = statement.where(
                or_(
                    row.created_at < before,
                    and_(row.created_at == before, row.id < str(query.before_id)),
                )
            )
        return list(
            self._db.scalars(
                statement.order_by(row.created_at.desc(), row.id.desc()).limit(
                    query.limit + 1
                )
            )
        )

    def get(self, owner: str, identifier: str, now: datetime, *, lock: bool = False):
        row = BoardMeetingRecord
        statement = select(row).where(self._visible(owner, now), row.id == identifier)
        return self._db.scalar(statement.with_for_update() if lock else statement)

    def add(self, row: BoardMeetingRecord) -> None:
        self._db.add(row)
        self._db.flush()

    def revise(self, row: BoardMeetingRecord, now: datetime, **changes: Any) -> bool:
        record = BoardMeetingRecord
        result = self._db.execute(
            update(record)
            .where(
                record.id == row.id,
                self._visible(row.owner_key, now),
                record.version == row.version,
            )
            .values(version=row.version + 1, **changes)
            .execution_options(synchronize_session="fetch")
        )
        return result.rowcount == 1
