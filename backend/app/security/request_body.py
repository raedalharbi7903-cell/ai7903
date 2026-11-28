"""Bounded raw ASGI body reader, independent of JSON parsing and authorization."""

import json
from typing import NoReturn

from fastapi import Request
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from app.core.exceptions import APIError


async def bounded_request_body(
    request: Request, *, limit: int, code_prefix: str, label: str
) -> bytes:
    """Call only after access/release gates; labels are trusted static strings."""
    lengths = request.headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            raise APIError(400, f"{code_prefix}_body_invalid", f"Invalid {label} body")
        try:
            length = int(lengths[0])
        except ValueError as error:
            raise APIError(
                400, f"{code_prefix}_body_invalid", f"Invalid {label} body"
            ) from error
        if length > limit:
            raise APIError(
                413,
                f"{code_prefix}_too_large",
                f"{label.capitalize()} body is too large",
            )
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(chunk) > limit - len(body):
                raise APIError(
                    413,
                    f"{code_prefix}_too_large",
                    f"{label.capitalize()} body is too large",
                )
            body.extend(chunk)
    except ClientDisconnect as error:
        raise APIError(
            400, f"{code_prefix}_body_invalid", f"Invalid {label} body"
        ) from error
    return bytes(body)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _reject_nonstandard_constant(_: str) -> NoReturn:
    raise ValueError("Nonstandard JSON constant")


def strict_json_model[T: BaseModel](payload: bytes, model: type[T]) -> T:
    """Validate previously bounded UTF-8 JSON without returning raw diagnostics."""
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
        return model.model_validate(value)
    except (ValueError, RecursionError):
        raise APIError(422, "validation_error", "Request validation failed") from None
