"""Manual follow-up only: no execution, integrations, permissions or grants."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import APIError, ConflictError, ResourceNotFoundError
from app.models.audit import AuditEvent
from app.models.governance import GovernanceProposalRecord
from app.models.governance_action import GovernanceActionRecord
from app.repositories.audit import AuditRepository
from app.schemas.governance_action import (
    GovernanceAction,
    GovernanceActionInput,
    GovernanceActionPage,
    GovernanceActionResolution,
)
from app.schemas.history import HistoryCursor, HistoryQuery
from app.security.identity import (
    SessionVerificationError,
    VerifiedSession,
    principal_key,
    validate_customer_session,
)
from app.services.governance import GovernancePolicy, _utc
from app.services.history_mutations import AuditPolicy


def _public(row: GovernanceActionRecord) -> GovernanceAction:
    return GovernanceAction(
        id=UUID(row.id),
        proposal_id=UUID(row.proposal_id),
        title=row.title,
        details=row.details,
        created_at=_utc(row.created_at),
        expires_at=_utc(row.expires_at),
        outcome=row.outcome,
        rationale=row.rationale,
        resolved_at=_utc(row.resolved_at) if row.resolved_at else None,
    )


class GovernanceActionService:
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
        self._policy = policy
        self._founder_issuer = founder_issuer
        self._founder_subject = founder_subject
        self._audit_policy = audit_policy
        self._audit = AuditRepository(session)
        self._clock = clock

    def _actor(self, actor: VerifiedSession) -> tuple[str, datetime]:
        now = self._clock()
        if now.utcoffset() is None:
            raise ValueError("Action clock must include timezone")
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

    def _parent(
        self,
        owner: str,
        proposal: UUID,
        now: datetime,
        *,
        lock: bool = False,
    ) -> GovernanceProposalRecord:
        parent = GovernanceProposalRecord
        query = select(parent).where(
            parent.id == str(proposal),
            parent.owner_key == owner,
            parent.expires_at > now,
        )
        if lock:
            query = query.with_for_update()
        item = self._session.scalar(query)
        if item is None:
            raise ResourceNotFoundError("Governance proposal")
        if item.status != "approved":
            raise ConflictError("Actions require a recorded approved proposal")
        return item

    def _audit_required(self) -> AuditPolicy:
        if self._audit_policy is None:
            raise APIError(
                503, "governance_write_unavailable", "Governance writing unavailable"
            )
        return self._audit_policy

    def _append(self, owner: str, identifier: str, now: datetime, action: str) -> None:
        policy = self._audit_required()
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

    @staticmethod
    def _alive(
        row: GovernanceActionRecord | None,
        parent: GovernanceProposalRecord,
        now: datetime,
    ) -> GovernanceActionRecord:
        if _utc(parent.expires_at) <= now:
            raise ResourceNotFoundError("Governance proposal")
        if row is None or _utc(row.expires_at) <= now:
            raise ResourceNotFoundError("Governance action")
        return row

    def page(
        self, actor: VerifiedSession, proposal: UUID, query: HistoryQuery
    ) -> GovernanceActionPage:
        query = HistoryQuery.model_validate(query.model_dump(warnings="error"))
        owner, now = self._actor(actor)
        parent = self._parent(owner, proposal, now)
        row = GovernanceActionRecord
        statement = select(row).where(
            row.owner_key == owner, row.proposal_id == parent.id, row.expires_at > now
        )
        if query.before_created_at is not None:
            stamp = _utc(query.before_created_at)
            statement = statement.where(
                or_(
                    row.created_at < stamp,
                    (row.created_at == stamp) & (row.id < str(query.before_id)),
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
        if _utc(parent.expires_at) <= current:
            raise ResourceNotFoundError("Governance proposal")
        items = [_public(item) for item in rows if _utc(item.expires_at) > current][
            : query.limit
        ]
        last = items[-1] if len(rows) > query.limit and items else None
        return GovernanceActionPage(
            items=items,
            next_cursor=(
                HistoryCursor(id=last.id, created_at=last.created_at) if last else None
            ),
        )

    def create(
        self, actor: VerifiedSession, proposal: UUID, payload: GovernanceActionInput
    ) -> GovernanceAction:
        self._audit_required()
        payload = GovernanceActionInput.model_validate(
            payload.model_dump(warnings="error")
        )
        owner, now = self._actor(actor)
        with self._session.begin():
            parent = self._parent(owner, proposal, now, lock=True)
            _, current = self._actor(actor)
            expiry = min(
                _utc(parent.expires_at),
                current + timedelta(seconds=self._policy.retention_seconds),
            )
            if expiry <= current:
                raise ResourceNotFoundError("Governance proposal")
            row = GovernanceActionRecord(
                id=str(uuid4()),
                proposal_id=parent.id,
                owner_key=owner,
                title=payload.title,
                details=payload.details,
                created_at=current,
                expires_at=expiry,
                policy_reference=self._policy.approval_reference,
            )
            self._session.add(row)
            self._session.flush()
            _, current = self._actor(actor)
            self._alive(row, parent, current)
            self._append(owner, row.id, current, "governance_action_recorded")
            _, current = self._actor(actor)
            result = _public(self._alive(row, parent, current))
        return result

    def resolve(
        self,
        actor: VerifiedSession,
        proposal: UUID,
        identifier: UUID,
        payload: GovernanceActionResolution,
    ) -> GovernanceAction:
        self._audit_required()
        payload = GovernanceActionResolution.model_validate(
            payload.model_dump(warnings="error")
        )
        owner, now = self._actor(actor)
        target = GovernanceActionRecord
        with self._session.begin():
            parent = self._parent(owner, proposal, now, lock=True)
            row = self._session.scalar(
                select(target)
                .where(
                    target.id == str(identifier),
                    target.proposal_id == parent.id,
                    target.owner_key == owner,
                    target.expires_at > now,
                )
                .with_for_update()
            )
            _, current = self._actor(actor)
            row = self._alive(row, parent, current)
            if row.outcome is not None:
                raise ConflictError("Action already resolved")
            updated = self._session.execute(
                update(target)
                .where(
                    target.id == row.id,
                    target.proposal_id == parent.id,
                    target.owner_key == owner,
                    target.expires_at > current,
                    target.outcome.is_(None),
                )
                .values(
                    outcome=payload.outcome,
                    rationale=payload.rationale,
                    resolved_at=current,
                )
                .execution_options(synchronize_session="fetch")
            )
            if updated.rowcount != 1:
                raise ConflictError("Action already resolved")
            self._append(owner, row.id, current, "governance_action_resolved")
            _, current = self._actor(actor)
            result = _public(self._alive(row, parent, current))
        return result
