from datetime import UTC, datetime

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.models.governance import GovernanceProposalRecord
from app.schemas.governance import Outcome, ProposalQuery


class GovernanceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _visible(owner: str, now: datetime):
        return and_(
            GovernanceProposalRecord.owner_key == owner,
            GovernanceProposalRecord.expires_at > now,
        )

    def page(self, owner: str, now: datetime, query: ProposalQuery):
        record = GovernanceProposalRecord
        statement = select(record).where(self._visible(owner, now))
        if query.status is not None:
            statement = statement.where(record.status == query.status)
        if query.before_created_at is not None:
            before = query.before_created_at.astimezone(UTC)
            statement = statement.where(
                or_(
                    record.created_at < before,
                    and_(
                        record.created_at == before,
                        record.id < str(query.before_id),
                    ),
                )
            )
        return list(
            self._session.scalars(
                statement.order_by(record.created_at.desc(), record.id.desc()).limit(
                    query.limit + 1
                )
            )
        )

    def get(self, owner: str, identifier: str, now: datetime, *, lock: bool = False):
        statement = select(GovernanceProposalRecord).where(
            GovernanceProposalRecord.id == identifier, self._visible(owner, now)
        )
        if lock:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def add(self, row: GovernanceProposalRecord) -> None:
        self._session.add(row)
        self._session.flush()

    def decide(
        self,
        row: GovernanceProposalRecord,
        outcome: Outcome,
        rationale: str,
        now: datetime,
    ) -> bool:
        result = self._session.execute(
            update(GovernanceProposalRecord)
            .where(
                GovernanceProposalRecord.id == row.id,
                self._visible(row.owner_key, now),
                GovernanceProposalRecord.status == "pending",
            )
            .values(status=outcome, rationale=rationale, decided_at=now)
            .execution_options(synchronize_session="fetch")
        )
        return result.rowcount == 1
