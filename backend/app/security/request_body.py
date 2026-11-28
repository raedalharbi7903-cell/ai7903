"""Bounded raw ASGI body reader, independent of JSON parsing and authorization."""

from fastapi import Request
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
