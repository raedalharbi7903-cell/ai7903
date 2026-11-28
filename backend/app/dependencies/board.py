"""Founder, approved purpose, and Origin checks before board storage."""

from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.core.exceptions import APIError
from app.dependencies.factories import DatabaseSession
from app.dependencies.governance import Configuration, FounderIdentity
from app.schemas.board import MeetingDecisionInput, MeetingInput, MinutesInput
from app.security.origin import require_exact_origin
from app.security.request_body import bounded_request_body, strict_json_model
from app.services.board import BoardPolicy, BoardService
from app.services.history_mutations import AuditPolicy

MAX_BOARD_BODY_BYTES = 96 * 1024


def require_board_policy(
    _actor: FounderIdentity, settings: Configuration
) -> BoardPolicy:
    if (
        not settings.board_enabled
        or settings.board_retention_seconds is None
        or settings.board_policy_reference is None
    ):
        raise APIError(503, "board_unavailable", "Board meetings are unavailable")
    return BoardPolicy(
        retention_seconds=settings.board_retention_seconds,
        approval_reference=settings.board_policy_reference,
    )


Policy = Annotated[BoardPolicy, Depends(require_board_policy)]


def require_board_write(
    policy: Policy, settings: Configuration, request: Request
) -> tuple[BoardPolicy, AuditPolicy]:
    if (
        settings.board_allowed_origin is None
        or settings.board_audit_retention_seconds is None
        or settings.board_audit_policy_reference is None
    ):
        raise APIError(503, "board_write_unavailable", "Board writing unavailable")
    require_exact_origin(
        request, settings.board_allowed_origin, "board_origin_rejected"
    )
    return policy, AuditPolicy(
        retention_seconds=settings.board_audit_retention_seconds,
        approval_reference=settings.board_audit_policy_reference,
    )


WritePolicy = Annotated[tuple[BoardPolicy, AuditPolicy], Depends(require_board_write)]


async def _body[T: BaseModel](request: Request, model: type[T]) -> T:
    payload = await bounded_request_body(
        request,
        limit=MAX_BOARD_BODY_BYTES,
        code_prefix="board_request",
        label="board request",
    )
    return strict_json_model(payload, model)


async def meeting_body(_policy: WritePolicy, request: Request) -> MeetingInput:
    return await _body(request, MeetingInput)


async def minutes_body(_policy: WritePolicy, request: Request) -> MinutesInput:
    return await _body(request, MinutesInput)


async def board_decision_body(
    _policy: WritePolicy, request: Request
) -> MeetingDecisionInput:
    return await _body(request, MeetingDecisionInput)


NewMeeting = Annotated[MeetingInput, Depends(meeting_body)]
NewMinutes = Annotated[MinutesInput, Depends(minutes_body)]
NewMeetingDecision = Annotated[MeetingDecisionInput, Depends(board_decision_body)]


def _service(
    session: Session,
    settings: Settings,
    policy: BoardPolicy,
    audit_policy: AuditPolicy | None = None,
) -> BoardService:
    return BoardService(
        session,
        policy=policy,
        audit_policy=audit_policy,
        founder_issuer=settings.founder_identity_issuer,
        founder_subject=settings.founder_identity_subject,
    )


def get_board(
    policy: Policy, settings: Configuration, db: DatabaseSession
) -> BoardService:
    return _service(db, settings, policy)


def get_meeting_writer(
    _body: NewMeeting, policy: WritePolicy, settings: Configuration, db: DatabaseSession
) -> BoardService:
    return _service(db, settings, *policy)


def get_minutes_writer(
    _body: NewMinutes, policy: WritePolicy, settings: Configuration, db: DatabaseSession
) -> BoardService:
    return _service(db, settings, *policy)


def get_board_decision_writer(
    _body: NewMeetingDecision,
    policy: WritePolicy,
    settings: Configuration,
    db: DatabaseSession,
) -> BoardService:
    return _service(db, settings, *policy)
