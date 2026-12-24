from __future__ import annotations

import re
from html import unescape
from typing import Any

RETRYABLE_STATUS = frozenset({429, 502, 503})
RETRYABLE_CODES = frozenset({500})
FALLBACK_RETRY_WAIT = 2.0
MAX_RETRY_WAIT = 60.0
EXCERPT_CHARS = 200

_ERROR_OPEN = re.compile(r"<error\b")
_ERROR_CODE = re.compile(r"""\bcode\s*=\s*["']?(\d+)""", re.IGNORECASE)
_ERROR_MESSAGE_KEYS = ("error", "message", "error_text", "error_message", "descr")


class XmlSearchError(Exception):
    """Base class for every error raised by the library."""

    def status(self) -> int | None:
        """HTTP status of the answer, when the server answered with a non-2xx status."""
        return None

    def code(self) -> int | None:
        """API error code: ``<error code="N">`` in XML or ``error_code`` in JSON."""
        return None

    def retry_after(self) -> float | None:
        """Seconds the server asked to wait before retrying, if any."""
        return None

    def is_unauthorized(self) -> bool:
        """Wrong ``user`` or ``key`` (code 100)."""
        return self.code() == 100

    def is_empty_query(self) -> bool:
        """Empty query (code 15)."""
        return self.code() == 15

    def is_fetch_failed(self) -> bool:
        """The SERP could not be fetched after several attempts (code 500); the limit is not spent."""
        return self.code() == 500

    def is_rate_limited(self) -> bool:
        """HTTP 429."""
        return self.status() == 429

    def is_retryable(self) -> bool:
        """HTTP 429/502/503 or API code 500 — a temporary failure, safe to repeat."""
        return self.status() in RETRYABLE_STATUS or self.code() in RETRYABLE_CODES


class TransportError(XmlSearchError):
    """Network failure: connection error, timeout, protocol error."""

    def __init__(self, message: str, cause: Exception | None = None) -> None:
        super().__init__(message)
        self.cause = cause

    def is_retryable(self) -> bool:
        return True


class HttpError(XmlSearchError):
    """Non-2xx answer without a parseable API error inside."""

    def __init__(
        self,
        status: int,
        message: str = "",
        retry_after: float | None = None,
    ) -> None:
        super().__init__(f"{status} {message}".strip())
        self._status = status
        self.message = message
        self._retry_after = retry_after

    def status(self) -> int:
        return self._status

    def retry_after(self) -> float | None:
        return self._retry_after


class RateLimitedError(HttpError):
    """HTTP 429."""


_HTTP_ERROR_CLASSES: dict[int, type[HttpError]] = {429: RateLimitedError}


def http_error_for(status: int, message: str = "", retry_after: float | None = None) -> HttpError:
    return _HTTP_ERROR_CLASSES.get(status, HttpError)(status, message, retry_after)


class ApiError(XmlSearchError):
    """``<error code="N">message</error>`` in XML or ``{"error_code": N}`` in JSON.

    Known codes are raised as subclasses: ``UnauthorizedError`` (100), ``EmptyQueryError`` (15),
    ``FetchFailedError`` (500). Unknown codes stay ``ApiError``; ``except ApiError`` catches all of them.
    """

    def __init__(self, code: int | None, message: str = "", status: int | None = None) -> None:
        super().__init__(f"{code} {message}".strip())
        self.code_value = code
        self.message = message
        self._status = status

    def status(self) -> int | None:
        return self._status

    def code(self) -> int | None:
        return self.code_value

    def with_status(self, status: int) -> ApiError:
        return type(self)(self.code_value, self.message, status)


class UnauthorizedError(ApiError):
    """Wrong ``user`` or ``key`` (code 100)."""


class EmptyQueryError(ApiError):
    """Empty query (code 15)."""


class FetchFailedError(ApiError):
    """The SERP could not be fetched after several attempts (code 500); the limit is not spent."""


_API_ERROR_CLASSES: dict[int, type[ApiError]] = {
    100: UnauthorizedError,
    15: EmptyQueryError,
    500: FetchFailedError,
}


def api_error_for(code: int | None, message: str = "", status: int | None = None) -> ApiError:
    return _API_ERROR_CLASSES.get(code or -1, ApiError)(code, message, status)


class DecodeError(XmlSearchError):
    """The answer is not the format the documentation promises."""

    def __init__(self, message: str, body: str | None = None) -> None:
        super().__init__(message)
        self.body = body


def excerpt(body: str) -> str:
    text = " ".join(body.split())
    if text.startswith("<"):
        return "non-JSON response"
    return text[:EXCERPT_CHARS]


def xml_error(body: str) -> ApiError | None:
    """Parse the first ``<error>`` tag, or return ``None`` when there is none."""
    opened = _ERROR_OPEN.search(body)
    if opened is None:
        return None
    open_end = body.find(">", opened.end())
    if open_end < 0:
        return None
    tag = body[opened.start() : open_end + 1]
    matched = _ERROR_CODE.search(tag)
    code = int(matched.group(1)) if matched else None
    if tag.endswith("/>"):
        message = ""
    else:
        end = body.find("</error>", open_end)
        message = unescape(body[open_end + 1 : end if end >= 0 else len(body)]).strip()
    return api_error_for(code, message)


def json_error(item: dict[str, Any]) -> ApiError:
    """Build an error from a JSON object that carries ``error_code``."""
    code: Any = item.get("error_code")
    try:
        parsed: int | None = int(code)
    except (TypeError, ValueError):
        parsed = None
    message = next((str(item[key]) for key in _ERROR_MESSAGE_KEYS if item.get(key)), "")
    return api_error_for(parsed, message)
