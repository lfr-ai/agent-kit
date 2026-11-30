"""Pure ASGI request body limit with an RFC 9457 413 response."""

from http import HTTPStatus

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from platform_kit_runtime.presentation.middleware import ScopeType
from platform_kit_runtime.presentation.problems import ProblemCode, problem_response

_CONTENT_LENGTH = "content-length"
_HTTP_REQUEST = "http.request"


class RequestBodyTooLargeError(HTTPException):
    """Raised from ``receive`` when a streamed body crosses the limit.

    It subclasses ``HTTPException`` so FastAPI's body parsing re-raises it and
    the app's problem handlers answer 413 instead of a generic 400.
    """

    def __init__(self) -> None:
        """Create the 413 error; its detail never reaches the client."""
        super().__init__(status_code=HTTPStatus.CONTENT_TOO_LARGE)


class RequestBodyLimitMiddleware:
    """Reject HTTP request bodies above a byte limit, declared or streamed.

    A ``Content-Length`` above the limit is answered before the app runs. A
    streamed body is counted as the app reads it, and the read that crosses the
    limit raises ``RequestBodyTooLargeError`` for the app's problem handlers.
    The body is never buffered.
    """

    def __init__(self, app: ASGIApp, /, *, max_body_bytes: int) -> None:
        """Wrap ``app``; positional to match the ASGI middleware factory shape.

        Args:
            app (ASGIApp): Inner application.
            max_body_bytes (int): Largest accepted request body in bytes.
        """
        self.app = app
        self._max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Reject an oversized declared body or run the app with a counting receive.

        Args:
            scope (Scope): ASGI connection scope.
            receive (Receive): ASGI receive channel.
            send (Send): ASGI send channel.
        """
        if scope["type"] != ScopeType.HTTP:
            await self.app(scope, receive, send)
            return
        length = _declared_length(scope, max_body_bytes=self._max_body_bytes)
        if length > self._max_body_bytes:
            too_large = problem_response(
                status=HTTPStatus.CONTENT_TOO_LARGE, code=ProblemCode.CONTENT_TOO_LARGE
            )
            await too_large(scope, receive, send)
            return
        counting = _CountingReceive(receive, max_body_bytes=self._max_body_bytes)
        await self.app(scope, counting, send)


class _CountingReceive:
    """Pass ASGI messages through and raise once the body exceeds the limit."""

    def __init__(self, receive: Receive, /, *, max_body_bytes: int) -> None:
        """Wrap ``receive`` with a running body byte count.

        Args:
            receive (Receive): ASGI receive channel to wrap.
            max_body_bytes (int): Largest accepted request body in bytes.
        """
        self._receive = receive
        self._max_body_bytes = max_body_bytes
        self._received = 0

    async def __call__(self) -> Message:
        """Return the next message, raising ``RequestBodyTooLargeError`` past the limit."""
        message = await self._receive()
        if message["type"] == _HTTP_REQUEST:
            self._received += len(message.get("body", b""))
            if self._received > self._max_body_bytes:
                raise RequestBodyTooLargeError
        return message


def _declared_length(scope: Scope, *, max_body_bytes: int) -> int:
    """Return a declared length capped at one above the limit, or 0 to count instead."""
    values = Headers(scope=scope).getlist(_CONTENT_LENGTH)
    if len(values) != 1:
        return 0
    value = values[0].strip()
    if not value.isascii() or not value.isdigit():
        return 0
    value = value.lstrip("0") or "0"
    maximum = str(max_body_bytes)
    # Compare normalized decimals before converting untrusted, possibly huge input.
    if (len(value), value) > (len(maximum), maximum):
        return max_body_bytes + 1
    return int(value)
