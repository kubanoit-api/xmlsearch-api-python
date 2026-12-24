import asyncio

import httpx
import pytest

from xmlsearch_api import (
    DEFAULT_BASE_URL,
    ApiError,
    AsyncBatch,
    AsyncClient,
    AsyncSearch,
    Batch,
    Client,
    Device,
    Search,
    TransportError,
)

from support import BASE_URL, Server, fixture, ok, status, transport_error, xml


def test_credentials_are_required():
    with pytest.raises(ValueError, match="XMLSEARCH_USER"):
        Client()
    with pytest.raises(ValueError):
        Client("user")
    with pytest.raises(ValueError):
        Client("", "key")


def test_credentials_come_from_environment(monkeypatch):
    monkeypatch.setenv("XMLSEARCH_USER", "env-user")
    monkeypatch.setenv("XMLSEARCH_KEY", "env-key")
    server = Server([ok(fixture("search.json"))])
    with Client(base_url=BASE_URL, http=httpx.Client(transport=server.transport)) as client:
        client.search("пицца").send()
    assert server.recorded.query("user") == "env-user"
    assert server.recorded.query("key") == "env-key"


def test_explicit_credentials_win_over_environment(monkeypatch):
    monkeypatch.setenv("XMLSEARCH_USER", "env-user")
    monkeypatch.setenv("XMLSEARCH_KEY", "env-key")
    server = Server([ok(fixture("search.json"))])
    server.client().search("пицца").send()
    assert server.recorded.query("user") == "user"
    assert server.recorded.query("key") == "secret"


def test_defaults_and_base_url_normalisation():
    client = Client("user", "secret", base_url="https://example.com/")
    assert client.base_url == "https://example.com"
    assert Client("user", "secret").base_url == DEFAULT_BASE_URL
    assert client.timeout == 60.0
    assert client.retries == 2
    assert "secret" not in repr(client)
    assert "secret" not in repr(client.search("пицца"))
    client.close()


def test_builders_are_bound_to_the_client_type():
    sync = Client("user", "secret")
    assert isinstance(sync.search("q"), Search)
    assert isinstance(sync.batch(["q"]), Batch)
    assert sync.search("q").query == "q"
    assert sync.batch(["a", "b"]).queries == ["a", "b"]
    sync.close()

    async def scenario():
        async with AsyncClient("user", "secret") as client:
            assert isinstance(client.search("q"), AsyncSearch)
            assert isinstance(client.batch(["q"]), AsyncBatch)

    asyncio.run(scenario())


def test_health():
    assert Server([xml(fixture("health.xml"))]).client().health() is True
    assert Server([status(503, "<ok/>")]).client().health() is False
    assert Server([ok("{}")]).client().health() is False
    server = Server([xml(fixture("health.xml"))])
    server.client().health()
    assert server.recorded[0].url.path == "/health"
    assert server.recorded[0].method == "GET"
    with pytest.raises(TransportError):
        Server([transport_error(httpx.ConnectError("refused"))]).client().health()


def test_context_managers_close_the_pool():
    with Client("user", "secret", base_url=BASE_URL, http=httpx.Client()) as client:
        assert client._http.is_closed is False
    assert client._http.is_closed is True

    async def scenario():
        async with AsyncClient("user", "secret", base_url=BASE_URL, http=httpx.AsyncClient()) as client:
            assert not client._http.is_closed
        assert client._http.is_closed

    asyncio.run(scenario())


def test_request_headers():
    server = Server([ok(fixture("search.json"))])
    server.client().search("пицца").send()
    request = server.recorded[0]
    assert request.headers["user-agent"].startswith("xmlsearch-api-python/")
    assert "application/xml" in request.headers["accept"]


def test_async_client_search_batch_and_health():
    async def scenario():
        server = Server([ok(fixture("search.json")), xml(fixture("search.xml")), ok(fixture("batch.json")), ok(fixture("batch.json")), xml(fixture("health.xml"))])
        async with server.async_client() as client:
            serp = await client.search("что такое seo").device(Device.Mobile).send()
            assert serp.results[0].domain == "ru.wikipedia.org"
            assert server.recorded.queries("device") == ["mobile"]

            body = await client.search("пластиковые окна").send_xml()
            assert body.startswith("<?xml")

            items = await client.batch(["пластиковые окна", "купить велосипед", "ремонт холодильников"]).send()
            assert [item.ok for item in items] == [True, False, True]

            raw = await client.batch(["пластиковые окна"]).post().send_json()
            assert raw[0]["word"] == "пластиковые окна"
            assert server.recorded[3].method == "POST"
            assert server.recorded[3].content == "пластиковые окна".encode("utf-8")

            assert await client.health() is True
        assert len(server.recorded) == 5

    asyncio.run(scenario())


def test_async_client_retries_and_errors(sleeps):
    async def scenario():
        server = Server([transport_error(httpx.ReadTimeout("timed out")), xml(fixture("error.xml"))])
        async with server.async_client(retries=1) as client:
            with pytest.raises(ApiError) as caught:
                await client.search("пицца").send_xml()
        assert caught.value.is_unauthorized()
        assert len(server.recorded) == 2

    asyncio.run(scenario())
    assert sleeps == [2.0]
