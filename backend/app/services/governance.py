"""Persist explicit founder decisions only; nothing here dispatches an action."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.exceptions import APIError, ConflictError, ResourceNotFoundError
from app.core.retention import RetentionPolicy
from app.models.audit import AuditEvent
from app.models.governance import GovernanceProposalRecord
from app.repositories.audit import AuditRepository
from app.repositories.governance import GovernanceRepository
from app.schemas.governance import (
    DecisionInput,
    Proposal,
    ProposalInput,
    ProposalPage,
    ProposalQuery,
)
from app.schemas.history import HistoryCursor
from app.security.identity import (
    SessionVerificationError,
    VerifiedSession,
    principal_key,
    validate_customer_session,
)
from app.services.history_mutations import AuditPolicy


class GovernancePolicy(RetentionPolicy):
    """Purpose-specific approved retention; no default duration."""


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _proposal(row: GovernanceProposalRecord) -> Proposal:
    return Proposal(
        id=UUID(row.id),
        title=row.title,
        summary=row.summary,
        risk_classification=row.risk_classification,
        status=row.status,
        created_at=_utc(row.created_at),
        expires_at=_utc(row.expires_at),
        decided_at=_utc(row.decided_at) if row.decided_at is not None else None,
        rationale=row.rationale,
    )


class GovernanceService:
    def __init__(
        self,
        session: Session,
        *,
        policy: GovernancePolicy,
        founder_issuer: str | None,
        founder_subject: str | None,
        audit_policy: AuditPolicy | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._repository = GovernanceRepository(session)
        self._audit = AuditRepository(session)
        self._policy = GovernancePolicy.model_validate(
            policy.model_dump(warnings="error")
        )
        self._audit_policy = (
            AuditPolicy.model_validate(audit_policy.model_dump(warnings="error"))
            if audit_policy is not None
            else None
        )
        self._founder_issuer = founder_issuer
        self._founder_subject = founder_subject
        self._clock = clock

    def _actor(self, session: VerifiedSession) -> tuple[str, datetime]:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Governance clock must include timezone")
        try:
            verified = validate_customer_session(session, now)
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
    def _alive(row: GovernanceProposalRecord | None, now: datetime):
        if row is None or _utc(row.expires_at) <= now:
            raise ResourceNotFoundError("Governance proposal")
        return row

    def _audit_policy_required(self) -> AuditPolicy:
        if self._audit_policy is None:
            raise APIError(
                503, "governance_write_unavailable", "Governance writing unavailable"
            )
        return self._audit_policy

    def _audit_record(
        self, owner: str, identifier: str, now: datetime, action: str
    ) -> None:
        policy = self._audit_policy_required()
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

    def page(self, actor: VerifiedSession, query: ProposalQuery) -> ProposalPage:
        owner, now = self._actor(actor)
        query = ProposalQuery.model_validate(query.model_dump(warnings="error"))
        rows = self._repository.page(owner, now, query)
        _, current = self._actor(actor)
        visible = [row for row in rows if _utc(row.expires_at) > current]
        items = [_proposal(row) for row in visible[: query.limit]]
        last = items[-1] if len(rows) > query.limit and items else None
        return ProposalPage(
            items=items,
            next_cursor=(
                HistoryCursor(created_at=last.created_at, id=last.id) if last else None
            ),
        )

    def detail(self, actor: VerifiedSession, identifier: UUID) -> Proposal:
        owner, now = self._actor(actor)
        row = self._repository.get(owner, str(identifier), now)
        _, current = self._actor(actor)
        return _proposal(self._alive(row, current))

    def create(self, actor: VerifiedSession, payload: ProposalInput) -> Proposal:
        self._audit_policy_required()
        payload = ProposalInput.model_validate(payload.model_dump(warnings="error"))
        owner, now = self._actor(actor)
        with self._session.begin():
            row = GovernanceProposalRecord(
                id=str(uuid4()),
                owner_key=owner,
                title=payload.title,
                summary=payload.summary,
                risk_classification=payload.risk_classification,
                status="pending",
                created_at=now,
                expires_at=now + timedelta(seconds=self._policy.retention_seconds),
                policy_reference=self._policy.approval_reference,
            )
            self._repository.add(row)
            _, current = self._actor(actor)
            self._alive(row, current)
            self._audit_record(owner, row.id, current, "governance_proposal_created")
            _, current = self._actor(actor)
            result = _proposal(self._alive(row, current))
        return result

    def decide(
        self, actor: VerifiedSession, identifier: UUID, payload: DecisionInput
    ) -> Proposal:
        self._audit_policy_required()
        payload = DecisionInput.model_validate(payload.model_dump(warnings="error"))
        owner, now = self._actor(actor)
        with self._session.begin():
            row = self._repository.get(owner, str(identifier), now, lock=True)
            _, current = self._actor(actor)
            row = self._alive(row, current)
            if row.status != "pending" or not self._repository.decide(
                row, payload.outcome, payload.rationale, current
            ):
                raise ConflictError("Proposal already has a decision")
            _, current = self._actor(actor)
            self._alive(row, current)
            self._audit_record(
                owner, row.id, current, f"governance_proposal_{payload.outcome}"
            )
            _, current = self._actor(actor)
            result = _proposal(self._alive(row, current))
        return result
