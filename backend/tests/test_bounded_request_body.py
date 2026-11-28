"""Raw body guards use actual ASGI chunks and never parse or retain a payload."""

import asyncio

import pytest
from starlette.requests import Request

from app.core.exceptions import APIError
from app.security.request_body import bounded_request_body


def read(messages, headers=(), limit=4):
    pending = iter(messages)
    consumed = []

    async def receive():
        value = next(pending)
        consumed.append(value)
        return value

    request = Request({"type": "http", "headers": list(headers)}, receive)
    return (
        asyncio.run(
            bounded_request_body(
                request,
                limit=limit,
                code_prefix="synthetic",
                label="request",
            )
        ),
        consumed,
    )


def test_exact_limit_chunks_are_returned_unchanged():
    result, consumed = read(
        [
            {"type": "http.request", "body": b"ab", "more_body": True},
            {"type": "http.request", "body": b"cd", "more_body": False},
        ]
    )
    assert result == b"abcd" and len(consumed) == 2


def test_untrusted_declared_small_size_cannot_allow_stream_overflow():
    with pytest.raises(APIError) as failure:
        read(
            [
                {"type": "http.request", "body": b"abcd", "more_body": True},
                {"type": "http.request", "body": b"e", "more_body": False},
            ],
            headers=[(b"content-length", b"1")],
        )
    assert failure.value.status_code == 413


@pytest.mark.parametrize(
    "headers,status",
    [
        ([(b"content-length", b"5")], 413),
        ([(b"content-length", b"-1")], 400),
        ([(b"content-length", b"bad")], 400),
        ([(b"content-length", b"1"), (b"content-length", b"1")], 400),
    ],
)
def test_header_rejection_never_consumes_raw_body(headers, status):
    with pytest.raises(APIError) as failure:
        read([], headers=headers)
    assert failure.value.status_code == status


def test_client_disconnect_does_not_expose_native_error_or_partial_body():
    with pytest.raises(APIError) as failure:
        read(
            [
                {"type": "http.request", "body": b"PRI", "more_body": True},
                {"type": "http.disconnect"},
            ]
        )
    assert failure.value.status_code == 400
    assert failure.value.message == "Invalid request body"
