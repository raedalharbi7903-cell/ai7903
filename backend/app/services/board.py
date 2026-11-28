"""Manual meeting notes only: no automatic invitations, decisions, or actions."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.exceptions import APIError, ConflictError, ResourceNotFoundError
from app.core.retention import RetentionPolicy
from app.models.audit import AuditEvent
from app.models.board import BoardMeetingRecord
from app.repositories.audit import AuditRepository
from app.repositories.board import BoardRepository
from app.schemas.board import (
    MAX_DECISIONS,
    Meeting,
    MeetingDecisionInput,
    MeetingHeader,
    MeetingInput,
    MeetingPage,
    MinutesInput,
)
from app.schemas.history import HistoryCursor, HistoryQuery
from app.security.identity import (
    SessionVerificationError,
    VerifiedSession,
    principal_key,
    validate_customer_session,
)
from app.services.history_mutations import AuditPolicy


class BoardPolicy(RetentionPolicy):
    """Approved content-specific retention without default duration."""


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _header(row: BoardMeetingRecord) -> MeetingHeader:
    return MeetingHeader(
        id=UUID(row.id),
        title=row.title,
        created_at=_utc(row.created_at),
        expires_at=_utc(row.expires_at),
    )


def _meeting(row: BoardMeetingRecord) -> Meeting:
    return Meeting(
        **_header(row).model_dump(),
        agenda=row.agenda,
        minutes=row.minutes,
        decisions=list(row.decisions),
    )


class BoardService:
    def __init__(
        self,
        session: Session,
        *,
        policy: BoardPolicy,
        founder_issuer: str | None,
        founder_subject: str | None,
        audit_policy: AuditPolicy | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._repository = BoardRepository(session)
        self._audit = AuditRepository(session)
        self._policy = BoardPolicy.model_validate(policy.model_dump(warnings="error"))
        self._audit_policy = (
            AuditPolicy.model_validate(audit_policy.model_dump(warnings="error"))
            if audit_policy is not None
            else None
        )
        self._founder_issuer = founder_issuer
        self._founder_subject = founder_subject
        self._clock = clock

    def _actor(self, identity: VerifiedSession) -> tuple[str, datetime]:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Board clock must include timezone")
        try:
            verified = validate_customer_session(identity, now)
        except SessionVerificationError:
            raise APIError(401, "authentication_required", "Access denied") from None
        if (
            not self._founder_issuer
            or not self._founder_subject
            or verified.issuer != self._founder_issuer
            or verified.subject != self._founder_subject
            or not verified.mfa_verified
        ):
            raise APIError(403, "founder_access_required", "Access denied")
        return principal_key(verified), now.astimezone(UTC)

    @staticmethod
    def _alive(row: BoardMeetingRecord | None, now: datetime) -> BoardMeetingRecord:
        if row is None or _utc(row.expires_at) <= now:
            raise ResourceNotFoundError("Board meeting")
        return row

    def _require_audit(self) -> AuditPolicy:
        if self._audit_policy is None:
            raise APIError(503, "board_write_unavailable", "Board writing unavailable")
        return self._audit_policy

    def _record(self, owner: str, identifier: str, now: datetime, action: str) -> None:
        policy = self._require_audit()
        self._audit.append(
            AuditEvent(
                id=str(uuid4()),
                owner_key=owner,
                resource_id=identifier,
                action=action,
                occurred_at=now,
                expires_at=now + timedelta(seconds=policy.retention_seconds),
                policy_reference=policy.approval_reference,
            )
        )

    def page(self, actor: VerifiedSession, query: HistoryQuery) -> MeetingPage:
        owner, now = self._actor(actor)
        query = HistoryQuery.model_validate(query.model_dump(warnings="error"))
        rows = self._repository.page(owner, now, query)
        _, current = self._actor(actor)
        visible = [row for row in rows if _utc(row.expires_at) > current]
        items = [_header(row) for row in visible[: query.limit]]
        last = items[-1] if len(rows) > query.limit and items else None
        return MeetingPage(
            items=items,
            next_cursor=(
                HistoryCursor(id=last.id, created_at=last.created_at) if last else None
            ),
        )

    def detail(self, actor: VerifiedSession, identifier: UUID) -> Meeting:
        owner, now = self._actor(actor)
        row = self._repository.get(owner, str(identifier), now)
        _, current = self._actor(actor)
        return _meeting(self._alive(row, current))

    def create(self, actor: VerifiedSession, payload: MeetingInput) -> Meeting:
        self._require_audit()
        payload = MeetingInput.model_validate(payload.model_dump(warnings="error"))
        owner, now = self._actor(actor)
        with self._session.begin():
            row = BoardMeetingRecord(
                id=str(uuid4()),
                owner_key=owner,
                title=payload.title,
                agenda=payload.agenda,
                minutes=None,
                decisions=[],
                created_at=now,
                expires_at=now + timedelta(seconds=self._policy.retention_seconds),
                policy_reference=self._policy.approval_reference,
                version=1,
            )
            self._repository.add(row)
            _, current = self._actor(actor)
            self._alive(row, current)
            self._record(owner, row.id, current, "board_meeting_created")
            _, current = self._actor(actor)
            result = _meeting(self._alive(row, current))
        return result

    def _mutate(
        self,
        actor: VerifiedSession,
        identifier: UUID,
        action: str,
        changes: Callable[[BoardMeetingRecord], dict],
    ) -> Meeting:
        self._require_audit()
        owner, now = self._actor(actor)
        with self._session.begin():
            row = self._repository.get(owner, str(identifier), now, lock=True)
            _, current = self._actor(actor)
            row = self._alive(row, current)
            if not self._repository.revise(row, current, **changes(row)):
                raise ConflictError("Board meeting was changed")
            _, current = self._actor(actor)
            self._alive(row, current)
            self._record(owner, row.id, current, action)
            _, current = self._actor(actor)
            result = _meeting(self._alive(row, current))
        return result

    def minutes(
        self, actor: VerifiedSession, identifier: UUID, payload: MinutesInput
    ) -> Meeting:
        payload = MinutesInput.model_validate(payload.model_dump(warnings="error"))

        def change(row: BoardMeetingRecord) -> dict:
            if row.minutes is not None:
                raise ConflictError("Board minutes were already recorded")
            return {"minutes": payload.minutes}

        return self._mutate(actor, identifier, "board_minutes_recorded", change)

    def decision(
        self, actor: VerifiedSession, identifier: UUID, payload: MeetingDecisionInput
    ) -> Meeting:
        payload = MeetingDecisionInput.model_validate(
            payload.model_dump(warnings="error")
        )

        def change(row: BoardMeetingRecord) -> dict:
            if len(row.decisions) >= MAX_DECISIONS:
                raise ConflictError("Board meeting decision limit reached")
            return {"decisions": [*row.decisions, payload.decision]}

        return self._mutate(actor, identifier, "board_decision_recorded", change)
