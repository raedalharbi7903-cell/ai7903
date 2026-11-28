"""Customer-owned tickets and separately founder/MFA-protected support management."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.dependencies.history import CustomerIdentity, private_history_response
from app.dependencies.support import (
    CustomerMessage,
    FounderIdentity,
    FounderMessage,
    FounderStatus,
    TicketCreate,
    get_customer_support,
    get_founder_support,
    get_support_creator,
    get_support_customer_writer,
    get_support_founder_writer,
    get_support_status_writer,
)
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
from app.services.support import SupportService

private = [Depends(private_history_response)]
router = APIRouter(prefix="/support/tickets", tags=["support"], dependencies=private)
founder_router = APIRouter(
    prefix="/founder/support/tickets",
    tags=["founder-support"],
    dependencies=private,
)
CustomerReader = Annotated[SupportService, Depends(get_customer_support)]
FounderReader = Annotated[SupportService, Depends(get_founder_support)]
Creator = Annotated[SupportService, Depends(get_support_creator)]
CustomerWriter = Annotated[SupportService, Depends(get_support_customer_writer)]
FounderWriter = Annotated[SupportService, Depends(get_support_founder_writer)]
StatusWriter = Annotated[SupportService, Depends(get_support_status_writer)]


def body_schema(model: type[BaseModel]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


@router.get("", response_model=SupportTicketPage, summary="List the customer's tickets")
def customer_tickets(
    service: CustomerReader,
    identity: CustomerIdentity,
    query: Annotated[SupportQuery, Query()],
) -> SupportTicketPage:
    return service.page(identity, query)


@router.post(
    "",
    response_model=SupportTicketDetail,
    status_code=201,
    summary="Explicitly create a private support ticket",
    openapi_extra=body_schema(SupportTicketCreate),
)
def create_ticket(
    payload: TicketCreate,
    service: Creator,
    identity: CustomerIdentity,
) -> SupportTicketDetail:
    return service.create(identity, payload)


@router.get("/{identifier}", response_model=SupportTicketDetail)
def customer_ticket(
    identifier: UUID,
    service: CustomerReader,
    identity: CustomerIdentity,
    query: Annotated[SupportQuery, Query()],
) -> SupportTicketDetail:
    return service.detail(identity, identifier, query)


@router.post(
    "/{identifier}/messages",
    response_model=SupportMessage,
    status_code=201,
    summary="Explicitly reply to an owned open ticket",
    openapi_extra=body_schema(SupportMessageInput),
)
def customer_message(
    identifier: UUID,
    payload: CustomerMessage,
    service: CustomerWriter,
    identity: CustomerIdentity,
) -> SupportMessage:
    return service.reply(identity, identifier, payload)


@founder_router.get("", response_model=SupportTicketPage)
def founder_tickets(
    service: FounderReader,
    identity: FounderIdentity,
    query: Annotated[SupportQuery, Query()],
) -> SupportTicketPage:
    return service.founder_page(identity, query)


@founder_router.get("/{identifier}", response_model=SupportTicketDetail)
def founder_ticket(
    identifier: UUID,
    service: FounderReader,
    identity: FounderIdentity,
    query: Annotated[SupportQuery, Query()],
) -> SupportTicketDetail:
    return service.founder_detail(identity, identifier, query)


@founder_router.post(
    "/{identifier}/messages",
    response_model=SupportMessage,
    status_code=201,
    openapi_extra=body_schema(SupportMessageInput),
)
def founder_message(
    identifier: UUID,
    payload: FounderMessage,
    service: FounderWriter,
    identity: FounderIdentity,
) -> SupportMessage:
    return service.founder_reply(identity, identifier, payload)


@founder_router.post(
    "/{identifier}/status",
    response_model=SupportTicketItem,
    openapi_extra=body_schema(SupportStatusInput),
)
def founder_status(
    identifier: UUID,
    payload: FounderStatus,
    service: StatusWriter,
    identity: FounderIdentity,
) -> SupportTicketItem:
    return service.set_status(identity, identifier, payload)
