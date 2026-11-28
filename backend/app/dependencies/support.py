"""Trusted support/founder gates run before bounded body parsing and DB access."""

import json
from typing import Annotated, NoReturn

from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.core.exceptions import APIError
from app.dependencies.factories import DatabaseSession
from app.dependencies.history import CustomerIdentity
from app.schemas.support import (
    SupportMessageInput,
    SupportStatusInput,
    SupportTicketCreate,
)
from app.security.dependencies import require_founder_session
from app.security.identity import VerifiedSession
from app.security.origin import require_exact_origin
from app.security.request_body import bounded_request_body
from app.services.history_mutations import AuditPolicy
from app.services.support import SupportPolicy, SupportService

MAX_SUPPORT_BODY_BYTES = 64 * 1024
FounderIdentity = Annotated[VerifiedSession, Depends(require_founder_session)]
Configuration = Annotated[Settings, Depends(get_settings)]


def configured_support_policy(settings: Settings) -> SupportPolicy:
    if (
        not settings.support_enabled
        or settings.support_retention_seconds is None
        or settings.support_policy_reference is None
    ):
        raise APIError(503, "support_unavailable", "Support is unavailable")
    return SupportPolicy(
        retention_seconds=settings.support_retention_seconds,
        approval_reference=settings.support_policy_reference,
    )


def require_customer_support_policy(
    _identity: CustomerIdentity,
    settings: Configuration,
) -> SupportPolicy:
    return configured_support_policy(settings)


def require_founder_support_policy(
    _identity: FounderIdentity,
    settings: Configuration,
) -> SupportPolicy:
    return configured_support_policy(settings)


CustomerPolicy = Annotated[SupportPolicy, Depends(require_customer_support_policy)]
FounderPolicy = Annotated[SupportPolicy, Depends(require_founder_support_policy)]


def mutation_policy(
    request: Request, settings: Settings, policy: SupportPolicy
) -> tuple[SupportPolicy, AuditPolicy]:
    if (
        settings.support_audit_retention_seconds is None
        or settings.support_audit_policy_reference is None
        or settings.support_allowed_origin is None
    ):
        raise APIError(
            503, "support_mutation_unavailable", "Support writing unavailable"
        )
    require_exact_origin(
        request, settings.support_allowed_origin, "support_origin_rejected"
    )
    return policy, AuditPolicy(
        retention_seconds=settings.support_audit_retention_seconds,
        approval_reference=settings.support_audit_policy_reference,
    )


def require_customer_support_write(
    policy: CustomerPolicy,
    request: Request,
    settings: Configuration,
) -> tuple[SupportPolicy, AuditPolicy]:
    return mutation_policy(request, settings, policy)


def require_founder_support_write(
    policy: FounderPolicy,
    request: Request,
    settings: Configuration,
) -> tuple[SupportPolicy, AuditPolicy]:
    return mutation_policy(request, settings, policy)


CustomerWrite = Annotated[
    tuple[SupportPolicy, AuditPolicy], Depends(require_customer_support_write)
]
FounderWrite = Annotated[
    tuple[SupportPolicy, AuditPolicy], Depends(require_founder_support_write)
]


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _reject_nonstandard_constant(_: str) -> NoReturn:
    raise ValueError("Nonstandard JSON constant")


async def parse_support_body[T: BaseModel](request: Request, model: type[T]) -> T:
    payload = await bounded_request_body(
        request,
        limit=MAX_SUPPORT_BODY_BYTES,
        code_prefix="support_request",
        label="support request",
    )
    try:
        # Decode explicitly: json.loads(bytes) also accepts UTF-16 and UTF-32.
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
        return model.model_validate(value)
    except (ValueError, RecursionError):
        # Includes encoding/JSON/schema failures; never attach body diagnostics.
        raise APIError(422, "validation_error", "Request validation failed") from None


async def require_ticket_create(
    _policies: CustomerWrite,
    request: Request,
) -> SupportTicketCreate:
    return await parse_support_body(request, SupportTicketCreate)


async def require_customer_message(
    _policies: CustomerWrite,
    request: Request,
) -> SupportMessageInput:
    return await parse_support_body(request, SupportMessageInput)


async def require_founder_message(
    _policies: FounderWrite,
    request: Request,
) -> SupportMessageInput:
    return await parse_support_body(request, SupportMessageInput)


async def require_founder_status(
    _policies: FounderWrite,
    request: Request,
) -> SupportStatusInput:
    return await parse_support_body(request, SupportStatusInput)


TicketCreate = Annotated[SupportTicketCreate, Depends(require_ticket_create)]
CustomerMessage = Annotated[SupportMessageInput, Depends(require_customer_message)]
FounderMessage = Annotated[SupportMessageInput, Depends(require_founder_message)]
FounderStatus = Annotated[SupportStatusInput, Depends(require_founder_status)]


def support_service(
    session: Session,
    settings: Settings,
    policy: SupportPolicy,
    audit: AuditPolicy | None = None,
) -> SupportService:
    return SupportService(
        session,
        policy=policy,
        audit_policy=audit,
        founder_issuer=settings.founder_identity_issuer,
        founder_subject=settings.founder_identity_subject,
    )


def get_customer_support(
    policy: CustomerPolicy,
    settings: Configuration,
    session: DatabaseSession,
) -> SupportService:
    return support_service(session, settings, policy)


def get_founder_support(
    policy: FounderPolicy,
    settings: Configuration,
    session: DatabaseSession,
) -> SupportService:
    return support_service(session, settings, policy)


def get_support_creator(
    _payload: TicketCreate,
    policies: CustomerWrite,
    settings: Configuration,
    session: DatabaseSession,
) -> SupportService:
    return support_service(session, settings, *policies)


def get_support_customer_writer(
    _payload: CustomerMessage,
    policies: CustomerWrite,
    settings: Configuration,
    session: DatabaseSession,
) -> SupportService:
    return support_service(session, settings, *policies)


def get_support_founder_writer(
    _payload: FounderMessage,
    policies: FounderWrite,
    settings: Configuration,
    session: DatabaseSession,
) -> SupportService:
    return support_service(session, settings, *policies)


def get_support_status_writer(
    _payload: FounderStatus,
    policies: FounderWrite,
    settings: Configuration,
    session: DatabaseSession,
) -> SupportService:
    return support_service(session, settings, *policies)
