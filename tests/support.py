from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

import xmlsearch_api.client as client_module
from xmlsearch_api import AsyncClient, Client

FIXTURES = Path(__file__).parent / "fixtures"
BASE_URL = "http://testserver"

Response = httpx.Response | Callable[[httpx.Request], httpx.Response]


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def ok(body: str, content_type: str = "application/json") -> httpx.Response:
    return httpx.Response(200, text=body, headers={"Content-Type": content_type})


def xml(body: str) -> httpx.Response:
    return ok(body, "application/xml")


def status(code: int, body: str = "", *, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(code, text=body, headers=headers or {})


def throttled() -> httpx.Response:
    return httpx.Response(429, text='{"message":"Слишком много запросов"}', headers={"Retry-After": "0"})


def transport_error(error: Exception) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    return handler


class Recorded:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __getitem__(self, index: int) -> httpx.Request:
        return self.requests[index]

    def __len__(self) -> int:
        return len(self.requests)

    @property
    def path(self) -> str:
        return self[0].url.path

    def query(self, key: str) -> str | None:
        return self[0].url.params.get(key)

    def queries(self, key: str) -> list[str]:
        return self[0].url.params.get_list(key)

    def body(self) -> str:
        return self[0].content.decode("utf-8")

    def timeout(self) -> dict[str, Any]:
        return self[0].extensions["timeout"]


class Server:
    """Queued answers for one test, like ``tests/support/mod.rs`` in the Rust client."""

    def __init__(self, responses: list[Response]) -> None:
        self.responses = list(responses)
        self.recorded = Recorded()
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.recorded.requests.append(request)
        if not self.responses:
            return httpx.Response(599, text="unexpected request")
        response = self.responses.pop(0)
        return response(request) if callable(response) else response

    def client(self, **options: Any) -> Client:
        return Client("user", "secret", base_url=BASE_URL, http=httpx.Client(transport=self.transport), **options)

    def async_client(self, **options: Any) -> AsyncClient:
        return AsyncClient("user", "secret", base_url=BASE_URL, http=httpx.AsyncClient(transport=self.transport), **options)


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    """Record retry waits instead of sleeping, for both the sync and the async client."""
    delays: list[float] = []

    async def sleep_async(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr(client_module, "_sleep", delays.append)
    monkeypatch.setattr(client_module, "_sleep_async", sleep_async)
    return delays
