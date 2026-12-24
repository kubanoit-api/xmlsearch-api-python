from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import httpx
from typing_extensions import Self

from ._version import __version__
from .errors import (
    FALLBACK_RETRY_WAIT,
    MAX_RETRY_WAIT,
    ApiError,
    DecodeError,
    TransportError,
    XmlSearchError,
    excerpt,
    http_error_for,
    json_error,
    xml_error,
)
from .models import BatchItem, SearchResponse, validate

DEFAULT_BASE_URL = "https://xmlsearch.online"
REQUEST_TIMEOUT = 60.0
AI_REQUEST_TIMEOUT = 180.0
DEFAULT_RETRIES = 2
USER_AGENT = f"xmlsearch-api-python/{__version__}"
USER_ENV = "XMLSEARCH_USER"
KEY_ENV = "XMLSEARCH_KEY"

_RETRY_AFTER = re.compile(r"^\s*(\d+)\s*$")


class Device(str, Enum):
    Mobile = "mobile"
    Desktop = "desktop"

    def __str__(self) -> str:
        return self.value


class Format(str, Enum):
    Xml = "xml"
    Json = "json"

    def __str__(self) -> str:
        return self.value


def _format(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After", "")
    matched = _RETRY_AFTER.match(value)
    return float(matched.group(1)) if matched else None


def _retry_delay(retry_after: float | None, attempt: int) -> float:
    return min(retry_after if retry_after is not None else FALLBACK_RETRY_WAIT * (attempt + 1), MAX_RETRY_WAIT)


def _body_api_error(body: str, *, batch: bool) -> ApiError | None:
    """API error carried by a 2xx answer: ``<error>`` in XML or ``error_code`` in JSON."""
    if body.lstrip().startswith("<"):
        if batch and "<batch" in body:
            return None
        return xml_error(body)
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if isinstance(data, dict):
        data = [data]
    if batch or not isinstance(data, list) or not data or not isinstance(data[0], dict):
        return None
    if "error_code" in data[0]:
        return json_error(data[0])
    return None


def _response_error(response: httpx.Response, *, batch: bool) -> XmlSearchError | None:
    """The error to raise for ``response``, or ``None`` when the answer is good."""
    body = response.text
    if 200 <= response.status_code < 300:
        return _body_api_error(body, batch=batch)
    api = _body_api_error(body, batch=False)
    if api is not None and api.code() is not None:
        return api.with_status(response.status_code)
    return http_error_for(response.status_code, excerpt(body), _retry_after(response))


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


async def _sleep_async(seconds: float) -> None:
    await asyncio.sleep(seconds)


@dataclass(frozen=True)
class _Prepared:
    method: str
    path: str
    params: list[tuple[str, str]]
    timeout: float
    batch: bool
    content: bytes | None = None
    headers: dict[str, str] = field(default_factory=dict)


class _Options:
    """Parameters shared by single and batch requests."""

    _params: list[tuple[str, str]]
    _timeout: float | None

    def param(self, key: str, value: Any) -> Self:
        """Add any query parameter that has no dedicated method."""
        self._params.append((key, _format(value)))
        return self

    def timeout(self, seconds: float) -> Self:
        """Per-request timeout in seconds (default: ``Client.timeout``)."""
        self._timeout = float(seconds)
        return self

    def lr(self, region: int) -> Self:
        """Region, Yandex geobase id (default 213, Moscow)."""
        return self.param("lr", region)

    def device(self, device: Device | str) -> Self:
        """Device: ``Device.Mobile`` (default) or ``Device.Desktop``."""
        return self.param("device", Device(device))

    def page(self, page: int) -> Self:
        """Page of the SERP, 0 is the first one."""
        return self.param("page", page)

    def related(self, on: bool = True) -> Self:
        """Extend ``related_queries`` with Yandex suggestions (on by default, no extra cost)."""
        return self.param("related", on)

    def ai(self, on: bool = True) -> Self:
        """Fetch the Alisa answer generated on the fly; costs ×10 limit and takes 5–10 s.

        Incompatible with ``top``/``pages``. Raises the request timeout to ``AI_REQUEST_TIMEOUT``.
        """
        if on and self._timeout is None:
            self._timeout = AI_REQUEST_TIMEOUT
        return self.param("ai", on)

    def ai_links(self, on: bool = True) -> Self:
        """Keep source links inside the Alisa answer text as ``<a href>``."""
        return self.param("ai_links", on)

    def top(self, top: int) -> Self:
        """Collect N organic results (1–100), paging through the SERP; 1 limit per page."""
        return self.param("top", top)

    def pages(self, pages: int) -> Self:
        """Fetch no more than N pages (1–10); 1 limit per page."""
        return self.param("pages", pages)

    def blocked(self, on: bool = True) -> Self:
        """International view: show domains blocked in Russia (hidden by default)."""
        return self.param("blocked", on)


class Search(_Options):
    """One query against ``GET /search_yandex/xml``."""

    def __init__(self, client: _BaseClient, query: str) -> None:
        self._client = client
        self._params = [("query", query)]
        self._timeout = None

    @property
    def query(self) -> str:
        return self._params[0][1]

    def _prepare(self, format: Format) -> _Prepared:
        return self._client._prepare("GET", "/search_yandex/xml", [*self._params, ("format", format.value)], self._timeout, batch=False)

    def send(self) -> SearchResponse:
        """Run the query and decode the JSON answer into ``SearchResponse``."""
        return decode_search(self._client._json(self._prepare(Format.Json), batch=False))

    def send_json(self) -> list[dict[str, Any]]:
        """Run the query and return the raw JSON answer (a list with one object)."""
        return self._client._json(self._prepare(Format.Json), batch=False)

    def send_xml(self) -> str:
        """Run the query and return the XML body as text (Yandex XML format)."""
        return self._client._xml(self._prepare(Format.Xml), batch=False)


class AsyncSearch(Search):
    async def send(self) -> SearchResponse:
        return decode_search(await self._client._json(self._prepare(Format.Json), batch=False))

    async def send_json(self) -> list[dict[str, Any]]:
        return await self._client._json(self._prepare(Format.Json), batch=False)

    async def send_xml(self) -> str:
        return await self._client._xml(self._prepare(Format.Xml), batch=False)


class Batch(_Options):
    """Several queries against ``GET``/``POST /search_yandex/batch``; the answer keeps the order."""

    def __init__(self, client: _BaseClient, queries: Iterable[str]) -> None:
        if isinstance(queries, str):
            raise TypeError("batch() takes several queries, pass a list or tuple")
        self._client = client
        self._queries = [query for query in (item.strip() for item in queries) if query]
        if not self._queries:
            raise ValueError("at least one query is required")
        self._params = []
        self._timeout = None
        self._post = False

    @property
    def queries(self) -> list[str]:
        return list(self._queries)

    def post(self) -> Self:
        """Send the queries in the request body, one per line, instead of the query string."""
        self._post = True
        return self

    def _prepare(self, format: Format) -> _Prepared:
        params = [*self._params, ("format", format.value)]
        content = None
        headers: dict[str, str] = {}
        method = "GET"
        if self._post:
            method = "POST"
            content = "\n".join(self._queries).encode("utf-8")
            headers["Content-Type"] = "text/plain; charset=utf-8"
        else:
            params = [("query", query) for query in self._queries] + params
        return self._client._prepare(method, "/search_yandex/batch", params, self._timeout, batch=True, content=content, headers=headers)

    def send(self) -> list[BatchItem]:
        """Run the batch and decode the JSON answer; a failed query gets ``error`` instead of ``response``."""
        return decode_batch(self._client._json(self._prepare(Format.Json), batch=True))

    def send_json(self) -> list[dict[str, Any]]:
        return self._client._json(self._prepare(Format.Json), batch=True)

    def send_xml(self) -> str:
        """Run the batch and return the XML body; per-query ``<error>`` blocks stay inside."""
        return self._client._xml(self._prepare(Format.Xml), batch=True)


class AsyncBatch(Batch):
    async def send(self) -> list[BatchItem]:
        return decode_batch(await self._client._json(self._prepare(Format.Json), batch=True))

    async def send_json(self) -> list[dict[str, Any]]:
        return await self._client._json(self._prepare(Format.Json), batch=True)

    async def send_xml(self) -> str:
        return await self._client._xml(self._prepare(Format.Xml), batch=True)


def decode_search(items: list[dict[str, Any]]) -> SearchResponse:
    if not items:
        raise DecodeError("empty response")
    return validate(SearchResponse, items[0])


def decode_batch(items: list[dict[str, Any]]) -> list[BatchItem]:
    decoded: list[BatchItem] = []
    for item in items:
        query = item.get("word")
        if "error_code" in item:
            decoded.append(BatchItem(query=query, error=json_error(item)))
        else:
            decoded.append(BatchItem(query=query, response=validate(SearchResponse, item)))
    return decoded


def _parse_items(body: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(body)
    except ValueError as error:
        raise DecodeError("non-JSON response", excerpt(body)) from error
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise DecodeError("JSON answer is not an array of objects", excerpt(body))
    return data


class _BaseClient:
    _search_class: type[Search]
    _batch_class: type[Batch]
    _http: httpx.Client | httpx.AsyncClient

    def __init__(
        self,
        user: str | None = None,
        key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = REQUEST_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        http: httpx.Client | httpx.AsyncClient,
    ) -> None:
        self.user = user or os.environ.get(USER_ENV) or ""
        self.key = key or os.environ.get(KEY_ENV) or ""
        if not self.user or not self.key:
            raise ValueError(f"user and key are required: pass them or set {USER_ENV} and {KEY_ENV}")
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.retries = int(retries)
        self._http = http
        self._http.headers["User-Agent"] = USER_AGENT
        self._http.headers["Accept"] = "application/xml, application/json, */*"

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self.base_url!r})"

    def search(self, query: str) -> Search:
        return self._search_class(self, query)

    def batch(self, queries: Iterable[str]) -> Batch:
        return self._batch_class(self, queries)

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _prepare(
        self,
        method: str,
        path: str,
        params: list[tuple[str, str]],
        timeout: float | None,
        *,
        batch: bool,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> _Prepared:
        return _Prepared(
            method=method,
            path=path,
            params=[("user", self.user), ("key", self.key), *params],
            timeout=self.timeout if timeout is None else timeout,
            batch=batch,
            content=content,
            headers=headers or {},
        )

    def _items(self, body: str, *, batch: bool) -> list[dict[str, Any]]:
        items = _parse_items(body)
        if not batch and items and "error_code" in items[0]:
            raise json_error(items[0])
        return items


class Client(_BaseClient):
    """Synchronous client; reuse one instance to keep the connection pool alive."""

    _search_class = Search
    _batch_class = Batch

    def __init__(
        self,
        user: str | None = None,
        key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = REQUEST_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        http: httpx.Client | None = None,
    ) -> None:
        super().__init__(user, key, base_url=base_url, timeout=timeout, retries=retries, http=http or httpx.Client(timeout=timeout))

    def close(self) -> None:
        """Close the connection pool."""
        self._http.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _send(self, prepared: _Prepared) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = self._http.request(
                    prepared.method,
                    self._url(prepared.path),
                    params=prepared.params,
                    content=prepared.content,
                    headers=prepared.headers,
                    timeout=prepared.timeout,
                )
            except httpx.TransportError as error:
                failure: XmlSearchError = TransportError(str(error), error)
                retry_after = None
            else:
                failure = _response_error(response, batch=prepared.batch)
                if failure is None:
                    return response
                retry_after = failure.retry_after()
            if attempt >= self.retries or not failure.is_retryable():
                raise failure
            _sleep(_retry_delay(retry_after, attempt))
            attempt += 1

    def _json(self, prepared: _Prepared, *, batch: bool) -> list[dict[str, Any]]:
        return self._items(self._xml(prepared, batch=batch), batch=batch)

    def _xml(self, prepared: _Prepared, *, batch: bool) -> str:
        return self._send(prepared).text

    def health(self) -> bool:
        """``GET /health``: ``True`` when the server answers ``<ok/>``."""
        try:
            response = self._http.get(self._url("/health"), timeout=self.timeout)
        except httpx.HTTPError as error:
            raise TransportError(str(error), error) from error
        return response.status_code == 200 and "<ok" in response.text


class AsyncClient(_BaseClient):
    """Asynchronous client; reuse one instance to keep the connection pool alive."""

    _search_class = AsyncSearch
    _batch_class = AsyncBatch

    def __init__(
        self,
        user: str | None = None,
        key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = REQUEST_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(user, key, base_url=base_url, timeout=timeout, retries=retries, http=http or httpx.AsyncClient(timeout=timeout))

    async def aclose(self) -> None:
        """Close the connection pool."""
        await self._http.aclose()

    async def __aenter__(self) -> AsyncClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _send(self, prepared: _Prepared) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = await self._http.request(
                    prepared.method,
                    self._url(prepared.path),
                    params=prepared.params,
                    content=prepared.content,
                    headers=prepared.headers,
                    timeout=prepared.timeout,
                )
            except httpx.TransportError as error:
                failure: XmlSearchError = TransportError(str(error), error)
                retry_after = None
            else:
                failure = _response_error(response, batch=prepared.batch)
                if failure is None:
                    return response
                retry_after = failure.retry_after()
            if attempt >= self.retries or not failure.is_retryable():
                raise failure
            await _sleep_async(_retry_delay(retry_after, attempt))
            attempt += 1

    async def _json(self, prepared: _Prepared, *, batch: bool) -> list[dict[str, Any]]:
        return self._items(await self._xml(prepared, batch=batch), batch=batch)

    async def _xml(self, prepared: _Prepared, *, batch: bool) -> str:
        return (await self._send(prepared)).text

    async def health(self) -> bool:
        """``GET /health``: ``True`` when the server answers ``<ok/>``."""
        try:
            response = await self._http.get(self._url("/health"), timeout=self.timeout)
        except httpx.HTTPError as error:
            raise TransportError(str(error), error) from error
        return response.status_code == 200 and "<ok" in response.text
