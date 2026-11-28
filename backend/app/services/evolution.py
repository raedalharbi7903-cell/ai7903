"""Persist human evaluations of local evidence. No workflow output executes work."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import APIError, ConflictError, ResourceNotFoundError
from app.core.retention import RetentionPolicy
from app.models.audit import AuditEvent
from app.models.evolution import EvolutionProposalRecord
from app.repositories.audit import AuditRepository
from app.schemas.evolution import (
    EvidenceKind,
    EvidenceReference,
    EvolutionEvaluationInput,
    EvolutionPage,
    EvolutionProposal,
    EvolutionProposalInput,
)
from app.schemas.history import HistoryCursor, HistoryQuery
from app.security.identity import (
    SessionVerificationError,
    VerifiedSession,
    principal_key,
    validate_customer_session,
)
from app.services.history_mutations import AuditPolicy


class EvolutionPolicy(RetentionPolicy):
    """Independent content policy for improvement proposals and evaluations."""


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _public(row: EvolutionProposalRecord) -> EvolutionProposal:
    return EvolutionProposal(
        id=UUID(row.id),
        title=row.title,
        summary=row.summary,
        evidence=row.evidence,
        evidence_sha256=row.evidence_sha256,
        created_at=_utc(row.created_at),
        expires_at=_utc(row.expires_at),
        outcome=row.outcome,
        rationale=row.rationale,
        evaluated_at=_utc(row.evaluated_at) if row.evaluated_at else None,
    )


class EvolutionService:
    def __init__(
        self,
        session: Session,
        *,
        policy: EvolutionPolicy,
        founder_issuer: str | None,
        founder_subject: str | None,
        evidence_resolver: Callable[[EvidenceKind], EvidenceReference | None],
        audit_policy: AuditPolicy | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._policy = policy
        self._audit = AuditRepository(session)
        self._audit_policy = audit_policy
        self._founder_issuer = founder_issuer
        self._founder_subject = founder_subject
        self._evidence = evidence_resolver
        self._clock = clock

    def _actor(self, actor: VerifiedSession) -> tuple[str, datetime]:
        now = self._clock()
        if now.utcoffset() is None:
            raise ValueError("Evolution clock must include timezone")
        try:
            verified = validate_customer_session(actor, now)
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

    def _audit_required(self) -> AuditPolicy:
        if self._audit_policy is None:
            raise APIError(
                503, "evolution_write_unavailable", "Evolution writing unavailable"
            )
        return self._audit_policy

    def _append(self, owner: str, row_id: str, now: datetime, action: str) -> None:
        policy = self._audit_required()
        self._audit.append(
            AuditEvent(
                id=str(uuid4()),
                owner_key=owner,
                resource_id=row_id,
                action=action,
                occurred_at=now,
                expires_at=now + timedelta(seconds=policy.retention_seconds),
                policy_reference=policy.approval_reference,
            )
        )

    @staticmethod
    def _active(
        row: EvolutionProposalRecord | None, now: datetime
    ) -> EvolutionProposalRecord:
        if row is None or _utc(row.expires_at) <= now:
            raise ResourceNotFoundError("Evolution proposal")
        return row

    def page(self, actor: VerifiedSession, query: HistoryQuery) -> EvolutionPage:
        owner, now = self._actor(actor)
        query = HistoryQuery.model_validate(query.model_dump(warnings="error"))
        row = EvolutionProposalRecord
        statement = select(row).where(row.owner_key == owner, row.expires_at > now)
        if query.before_created_at is not None:
            timestamp = _utc(query.before_created_at)
            statement = statement.where(
                or_(
                    row.created_at < timestamp,
                    (row.created_at == timestamp) & (row.id < str(query.before_id)),
                )
            )
        rows = list(
            self._session.scalars(
                statement.order_by(row.created_at.desc(), row.id.desc()).limit(
                    query.limit + 1
                )
            )
        )
        _, current = self._actor(actor)
        items = [_public(item) for item in rows if _utc(item.expires_at) > current][
            : query.limit
        ]
        last = items[-1] if len(rows) > query.limit and items else None
        return EvolutionPage(
            items=items,
            next_cursor=(
                HistoryCursor(created_at=last.created_at, id=last.id) if last else None
            ),
        )

    def create(
        self, actor: VerifiedSession, payload: EvolutionProposalInput
    ) -> EvolutionProposal:
        self._audit_required()
        payload = EvolutionProposalInput.model_validate(
            payload.model_dump(warnings="error")
        )
        owner, now = self._actor(actor)
        evidence = self._evidence(payload.evidence)
        if evidence is None or evidence.evidence != payload.evidence:
            raise APIError(
                503, "evolution_evidence_unavailable", "Evidence unavailable"
            )
        with self._session.begin():
            row = EvolutionProposalRecord(
                id=str(uuid4()),
                owner_key=owner,
                title=payload.title,
                summary=payload.summary,
                evidence=evidence.evidence,
                evidence_sha256=evidence.evidence_sha256,
                created_at=now,
                expires_at=now + timedelta(seconds=self._policy.retention_seconds),
                policy_reference=self._policy.approval_reference,
            )
            self._session.add(row)
            self._session.flush()
            _, current = self._actor(actor)
            self._active(row, current)
            self._append(owner, row.id, current, "evolution_proposal_created")
            _, current = self._actor(actor)
            result = _public(self._active(row, current))
        return result

    def evaluate(
        self,
        actor: VerifiedSession,
        identifier: UUID,
        payload: EvolutionEvaluationInput,
    ) -> EvolutionProposal:
        self._audit_required()
        payload = EvolutionEvaluationInput.model_validate(
            payload.model_dump(warnings="error")
        )
        owner, now = self._actor(actor)
        record = EvolutionProposalRecord
        with self._session.begin():
            row = self._session.scalar(
                select(record)
                .where(
                    record.id == str(identifier),
                    record.owner_key == owner,
                    record.expires_at > now,
                )
                .with_for_update()
            )
            _, current = self._actor(actor)
            row = self._active(row, current)
            if row.outcome is not None:
                raise ConflictError("Proposal already evaluated")
            available = self._evidence(row.evidence)
            if (
                available is None
                or available.evidence != row.evidence
                or available.evidence_sha256 != row.evidence_sha256
            ):
                raise ConflictError("Original proposal evidence is unavailable")
            _, current = self._actor(actor)
            self._active(row, current)
            updated = self._session.execute(
                update(record)
                .where(
                    record.id == row.id,
                    record.owner_key == owner,
                    record.expires_at > current,
                    record.outcome.is_(None),
                )
                .values(
                    outcome=payload.outcome,
                    rationale=payload.rationale,
                    evaluated_at=current,
                )
                .execution_options(synchronize_session="fetch")
            )
            if updated.rowcount != 1:
                raise ConflictError("Proposal already evaluated")
            self._append(owner, row.id, current, "evolution_evaluation_recorded")
            _, current = self._actor(actor)
            result = _public(self._active(row, current))
        return result
