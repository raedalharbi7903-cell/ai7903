"""Founder-only meeting records; no actions are dispatched."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.dependencies.board import (
    NewMeeting,
    NewMeetingDecision,
    NewMinutes,
    get_board,
    get_board_decision_writer,
    get_meeting_writer,
    get_minutes_writer,
)
from app.dependencies.governance import FounderIdentity
from app.dependencies.history import private_history_response
from app.schemas.board import (
    Meeting,
    MeetingDecisionInput,
    MeetingInput,
    MeetingPage,
    MinutesInput,
)
from app.schemas.history import HistoryQuery
from app.services.board import BoardService

router = APIRouter(
    prefix="/founder/board-meetings",
    tags=["founder-board"],
    dependencies=[Depends(private_history_response)],
)
Reader = Annotated[BoardService, Depends(get_board)]
Creator = Annotated[BoardService, Depends(get_meeting_writer)]
MinutesWriter = Annotated[BoardService, Depends(get_minutes_writer)]
DecisionWriter = Annotated[BoardService, Depends(get_board_decision_writer)]


def _body(model: type[BaseModel]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


@router.get("", response_model=MeetingPage)
def meetings(
    actor: FounderIdentity, service: Reader, query: Annotated[HistoryQuery, Query()]
) -> MeetingPage:
    return service.page(actor, query)


@router.get("/{identifier}", response_model=Meeting)
def meeting(actor: FounderIdentity, service: Reader, identifier: UUID) -> Meeting:
    return service.detail(actor, identifier)


@router.post(
    "", response_model=Meeting, status_code=201, openapi_extra=_body(MeetingInput)
)
def create(actor: FounderIdentity, service: Creator, payload: NewMeeting) -> Meeting:
    return service.create(actor, payload)


@router.post(
    "/{identifier}/minutes", response_model=Meeting, openapi_extra=_body(MinutesInput)
)
def record_minutes(
    actor: FounderIdentity,
    service: MinutesWriter,
    identifier: UUID,
    payload: NewMinutes,
) -> Meeting:
    return service.minutes(actor, identifier, payload)


@router.post(
    "/{identifier}/decisions",
    response_model=Meeting,
    openapi_extra=_body(MeetingDecisionInput),
)
def record_decision(
    actor: FounderIdentity,
    service: DecisionWriter,
    identifier: UUID,
    payload: NewMeetingDecision,
) -> Meeting:
    return service.decision(actor, identifier, payload)
