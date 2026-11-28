"""Explicit customer support and sole-founder management; never external AI."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.exceptions import APIError, ConflictError, ResourceNotFoundError
from app.core.retention import RetentionPolicy
from app.models.audit import AuditEvent
from app.models.support import SupportMessageRecord, SupportTicketRecord
from app.repositories.audit import AuditRepository
from app.repositories.support import SupportRepository
from app.schemas.history import HistoryCursor
from app.schemas.support import (
    SupportMessage,
    SupportMessageInput,
    SupportQuery,
    SupportStatusInput,
    SupportTicketCreate,
    SupportTicketDetail,
    SupportTicketItem,
    SupportTicketPage,
)
from app.security.identity import (
    SessionVerificationError,
    VerifiedSession,
    principal_key,
    validate_customer_session,
)
from app.services.history_mutations import AuditPolicy


class SupportPolicy(RetentionPolicy):
    """Purpose-specific configured retention; no duration or SLA default."""


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _query(value: SupportQuery) -> SupportQuery:
    if not isinstance(value, SupportQuery) or type(value.limit) is not int:
        raise ValueError("A bounded support query is required")
    return SupportQuery.model_validate(value.model_dump(warnings="error"))


def _cursor(query: SupportQuery):
    return (
        (_utc(query.before_created_at), str(query.before_id))
        if query.before_created_at is not None
        else None
    )


class SupportService:
    """Mutations own a fresh transaction; no hidden commits or automatic replies."""

    def __init__(
        self,
        session: Session,
        *,
        policy: SupportPolicy | None = None,
        audit_policy: AuditPolicy | None = None,
        founder_issuer: str | None = None,
        founder_subject: str | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._policy = (
            SupportPolicy.model_validate(policy.model_dump(warnings="error"))
            if policy is not None
            else None
        )
        self._audit_policy = (
            AuditPolicy.model_validate(audit_policy.model_dump(warnings="error"))
            if audit_policy is not None
            else None
        )
        self._founder_issuer = founder_issuer
        self._founder_subject = founder_subject
        self._clock = clock
        self._repository = SupportRepository(session)
        self._audit = AuditRepository(session)

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Support clock must be timezone aware")
        return now.astimezone(UTC)

    def _actor(self, identity: VerifiedSession, *, founder: bool = False):
        if self._policy is None:
            raise APIError(503, "support_unavailable", "Support is unavailable")
        now = self._now()
        try:
            actor = validate_customer_session(identity, now)
        except SessionVerificationError as error:
            raise APIError(401, "authentication_required", "Access denied") from error
        if founder and (
            not self._founder_issuer
            or not self._founder_subject
            or actor.issuer != self._founder_issuer
            or actor.subject != self._founder_subject
            or not actor.mfa_verified
        ):
            raise APIError(403, "founder_access_required", "Access denied")
        return principal_key(actor), now

    def _writing(self) -> None:
        if self._policy is None or self._audit_policy is None:
            raise APIError(
                503, "support_mutation_unavailable", "Support writing unavailable"
            )

    @staticmethod
    def _alive(ticket: SupportTicketRecord | None, now: datetime) -> None:
        if ticket is None or _utc(ticket.expires_at) <= now:
            raise ResourceNotFoundError("Support ticket")
        if now < _utc(ticket.created_at):
            raise ValueError("Support clock precedes ticket creation")

    def _ticket(self, identity, identifier: UUID, *, founder=False, lock=False):
        owner, now = self._actor(identity, founder=founder)
        ticket = (
            self._repository.founder_ticket(str(identifier), now, lock=lock)
            if founder
            else self._repository.ticket(owner, str(identifier), now, lock=lock)
        )
        owner, now = self._actor(identity, founder=founder)
        self._alive(ticket, now)
        if not founder and ticket.owner_key != owner:
            raise ResourceNotFoundError("Support ticket")
        return ticket, now

    @staticmethod
    def _item(row: SupportTicketRecord) -> SupportTicketItem:
        return SupportTicketItem(
            id=UUID(row.id),
            subject=row.subject,
            status=row.status,
            created_at=_utc(row.created_at),
            updated_at=_utc(row.updated_at),
            expires_at=_utc(row.expires_at),
        )

    @staticmethod
    def _message(row: SupportMessageRecord) -> SupportMessage:
        return SupportMessage(
            id=UUID(row.id),
            ticket_id=UUID(row.ticket_id),
            author=row.author,
            body=row.body,
            created_at=_utc(row.created_at),
        )

    def _append_audit(self, actor: str, identifier: str, action: str) -> None:
        now = self._now()
        self._audit.append(
            AuditEvent(
                id=str(uuid4()),
                owner_key=actor,
                resource_id=identifier,
                action=action,
                occurred_at=now,
                expires_at=now
                + timedelta(seconds=self._audit_policy.retention_seconds),
                policy_reference=self._audit_policy.approval_reference,
            )
        )

    def _page(self, identity, query, *, founder=False) -> SupportTicketPage:
        owner, now = self._actor(identity, founder=founder)
        query = _query(query)
        records = (
            self._repository.founder_page(now, query.limit, _cursor(query))
            if founder
            else self._repository.page(owner, now, query.limit, _cursor(query))
        )
        _, now = self._actor(identity, founder=founder)
        items = [self._item(row) for row in records if _utc(row.expires_at) > now]
        return SupportTicketPage(
            items=items,
            next_cursor=(
                HistoryCursor(created_at=items[-1].created_at, id=items[-1].id)
                if len(items) == query.limit
                else None
            ),
        )

    def page(self, identity: VerifiedSession, query: SupportQuery) -> SupportTicketPage:
        return self._page(identity, query)

    def founder_page(
        self, identity: VerifiedSession, query: SupportQuery
    ) -> SupportTicketPage:
        return self._page(identity, query, founder=True)

    def _detail(
        self, identity, identifier, query, *, founder=False
    ) -> SupportTicketDetail:
        query = _query(query)
        ticket, now = self._ticket(identity, identifier, founder=founder)
        records = self._repository.messages(
            ticket.owner_key, ticket.id, now, query.limit, _cursor(query)
        )
        _, now = self._actor(identity, founder=founder)
        self._alive(ticket, now)
        messages = [self._message(row) for row in records]
        return SupportTicketDetail(
            ticket=self._item(ticket),
            messages=messages,
            next_cursor=(
                HistoryCursor(created_at=messages[-1].created_at, id=messages[-1].id)
                if len(messages) == query.limit
                else None
            ),
        )

    def detail(
        self, identity: VerifiedSession, identifier: UUID, query: SupportQuery
    ) -> SupportTicketDetail:
        return self._detail(identity, identifier, query)

    def founder_detail(
        self, identity: VerifiedSession, identifier: UUID, query: SupportQuery
    ) -> SupportTicketDetail:
        return self._detail(identity, identifier, query, founder=True)

    def create(
        self, identity: VerifiedSession, payload: SupportTicketCreate
    ) -> SupportTicketDetail:
        self._writing()
        payload = SupportTicketCreate.model_validate(
            payload.model_dump(warnings="error")
        )
        owner, now = self._actor(identity)
        with self._session.begin():
            ticket = SupportTicketRecord(
                id=str(uuid4()),
                owner_key=owner,
                subject=payload.subject,
                status="open",
                created_at=now,
                updated_at=now,
                expires_at=now + timedelta(seconds=self._policy.retention_seconds),
                policy_reference=self._policy.approval_reference,
                version=1,
            )
            self._repository.add(ticket)
            message = SupportMessageRecord(
                id=str(uuid4()),
                ticket_id=ticket.id,
                owner_key=owner,
                author="customer",
                body=payload.body,
                created_at=now,
            )
            self._repository.add(message)
            self._append_audit(owner, ticket.id, "support.ticket_created")
            _, now = self._actor(identity)
            self._alive(ticket, now)
            result = SupportTicketDetail(
                ticket=self._item(ticket), messages=[self._message(message)]
            )
        return result

    def _reply(self, identity, identifier, payload, *, founder=False) -> SupportMessage:
        self._writing()
        payload = SupportMessageInput.model_validate(
            payload.model_dump(warnings="error")
        )
        try:
            with self._session.begin():
                ticket, now = self._ticket(
                    identity, identifier, founder=founder, lock=True
                )
                if ticket.status != "open":
                    raise ConflictError("Support ticket is closed")
                message = SupportMessageRecord(
                    id=str(uuid4()),
                    ticket_id=ticket.id,
                    owner_key=ticket.owner_key,
                    author="founder" if founder else "customer",
                    body=payload.body,
                    created_at=now,
                )
                self._repository.add(message)
                ticket.updated_at = now
                # Force an optimistic check even when timestamp precision means
                # another reply has the same updated_at. PG also locks the row.
                ticket.version += 1
                actor, now = self._actor(identity, founder=founder)
                self._alive(ticket, now)
                self._append_audit(actor, message.id, "support.message_created")
                _, now = self._actor(identity, founder=founder)
                self._alive(ticket, now)
                result = self._message(message)
            return result
        except StaleDataError as error:
            raise APIError(
                409, "support_retry_required", "Retry support operation"
            ) from error

    def reply(
        self, identity: VerifiedSession, identifier: UUID, payload: SupportMessageInput
    ) -> SupportMessage:
        return self._reply(identity, identifier, payload)

    def founder_reply(
        self, identity: VerifiedSession, identifier: UUID, payload: SupportMessageInput
    ) -> SupportMessage:
        return self._reply(identity, identifier, payload, founder=True)

    def set_status(
        self, identity: VerifiedSession, identifier: UUID, payload: SupportStatusInput
    ) -> SupportTicketItem:
        self._writing()
        payload = SupportStatusInput.model_validate(
            payload.model_dump(warnings="error")
        )
        try:
            with self._session.begin():
                ticket, now = self._ticket(
                    identity, identifier, founder=True, lock=True
                )
                if ticket.status != payload.status:
                    ticket.status = payload.status
                    ticket.updated_at = now
                    ticket.version += 1
                    actor, now = self._actor(identity, founder=True)
                    self._append_audit(actor, ticket.id, "support.status_changed")
                    _, now = self._actor(identity, founder=True)
                    self._alive(ticket, now)
                result = self._item(ticket)
            return result
        except StaleDataError as error:
            raise APIError(
                409, "support_retry_required", "Retry support operation"
            ) from error
