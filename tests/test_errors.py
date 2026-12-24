import httpx
import pytest

from xmlsearch_api import (
    DEFAULT_RETRIES,
    ApiError,
    DecodeError,
    EmptyQueryError,
    FetchFailedError,
    HttpError,
    RateLimitedError,
    TransportError,
    UnauthorizedError,
    XmlSearchError,
)

from support import Server, fixture, ok, status, throttled, transport_error, xml
from xmlsearch_api.errors import http_error_for, json_error, xml_error


def test_throttling_is_retried_and_retry_after_is_honored(sleeps):
    server = Server([throttled(), throttled(), ok(fixture("search.json"))])
    serp = server.client().search("пицца").send()
    assert serp.word == "что такое seo"
    assert len(server.recorded) == 3
    assert sleeps == [0.0, 0.0]


def test_retry_falls_back_to_growing_wait(sleeps):
    server = Server([status(503, "bad gateway"), ok(fixture("search.json"))])
    server.client().search("пицца").send()
    assert sleeps == [2.0]


def test_retries_are_exhausted(sleeps):
    server = Server([status(503, "bad gateway")] * (DEFAULT_RETRIES + 1))
    with pytest.raises(HttpError) as caught:
        server.client().search("пицца").send()
    assert len(server.recorded) == DEFAULT_RETRIES + 1
    assert caught.value.status() == 503
    assert caught.value.message == "bad gateway"
    assert str(caught.value) == "503 bad gateway"
    assert caught.value.is_retryable()
    assert caught.value.code() is None


def test_retries_can_be_disabled(sleeps):
    server = Server([status(502, ""), ok(fixture("search.json"))])
    with pytest.raises(HttpError):
        server.client(retries=0).search("пицца").send()
    assert len(server.recorded) == 1
    assert sleeps == []


def test_non_retryable_status_is_not_retried(sleeps):
    server = Server([status(404, "not found")])
    with pytest.raises(HttpError) as caught:
        server.client().search("пицца").send()
    assert caught.value.status() == 404
    assert not caught.value.is_retryable()
    assert len(server.recorded) == 1


def test_fetch_failed_code_is_retried(sleeps):
    server = Server([xml('<yandexsearch version="1.0"><response><error code="500">Не удалось снять выдачу</error></response></yandexsearch>'), xml(fixture("search.xml"))])
    body = server.client().search("пицца").send_xml()
    assert body.startswith("<?xml")
    assert len(server.recorded) == 2
    assert sleeps == [2.0]


def test_unauthorized_is_not_retried(sleeps):
    server = Server([xml(fixture("error.xml"))])
    with pytest.raises(UnauthorizedError) as caught:
        server.client().search("пицца").send_xml()
    assert isinstance(caught.value, ApiError)
    assert caught.value.is_unauthorized()
    assert len(server.recorded) == 1


def test_empty_query_code(sleeps):
    server = Server([xml('<error code="15">Пустой запрос</error>')])
    with pytest.raises(EmptyQueryError) as caught:
        server.client().search("").send_xml()
    assert caught.value.code() == 15
    assert caught.value.is_empty_query()
    assert not caught.value.is_retryable()


def test_network_timeout_is_retried_then_reported(sleeps):
    server = Server([transport_error(httpx.ReadTimeout("timed out")), transport_error(httpx.ConnectError("refused")), ok(fixture("search.json"))])
    server.client().search("пицца").send()
    assert len(server.recorded) == 3
    server = Server([transport_error(httpx.ReadTimeout("timed out"))] * 3)
    with pytest.raises(TransportError) as caught:
        server.client().search("пицца").send()
    assert isinstance(caught.value.cause, httpx.ReadTimeout)
    assert caught.value.is_retryable()


def test_transport_errors_have_no_status(sleeps):
    server = Server([transport_error(httpx.ConnectError("refused"))])
    with pytest.raises(XmlSearchError) as caught:
        server.client(retries=0).search("пицца").send()
    assert isinstance(caught.value, TransportError)
    assert caught.value.status() is None
    assert caught.value.code() is None
    assert caught.value.retry_after() is None


def test_decode_error_keeps_body(sleeps):
    server = Server([ok("not json at all", "text/plain")])
    with pytest.raises(DecodeError) as caught:
        server.client().search("пицца").send()
    assert caught.value.body == "not json at all"


def test_http_error_excerpt_is_collapsed_and_cut(sleeps):
    server = Server([status(502, "  <html>\n   <body>Broken\n\n  </body> </html>  ")])
    with pytest.raises(HttpError) as caught:
        server.client(retries=0).search("пицца").send()
    assert caught.value.message == "non-JSON response"
    assert str(caught.value) == "502 non-JSON response"


def test_error_message_entities_are_unescaped(sleeps):
    server = Server([xml('<error code="37">Параметр pages должен быть от 1 до 20 &amp; кратным 10 &quot;строк&quot;</error>')])
    with pytest.raises(ApiError) as caught:
        server.client().search("пицца").send_xml()
    assert caught.value.message == 'Параметр pages должен быть от 1 до 20 & кратным 10 "строк"'


def test_rate_limited_helper(sleeps):
    assert HttpError(429).is_rate_limited()
    assert not ApiError(429).is_rate_limited()
    assert ApiError(500).is_fetch_failed()
    assert not ApiError(None, "no code").is_retryable()


def test_known_codes_are_typed(sleeps):
    assert isinstance(json_error({"error_code": 100, "error": "x"}), UnauthorizedError)
    assert isinstance(xml_error('<error code="15">x</error>'), EmptyQueryError)
    assert isinstance(xml_error('<error code="500">x</error>'), FetchFailedError)
    unknown = xml_error('<error code="37">x</error>')
    assert type(unknown) is ApiError and unknown.code() == 37
    typed = xml_error('<error code="100">x</error>').with_status(401)
    assert type(typed) is UnauthorizedError and typed.status() == 401
    assert type(http_error_for(429, "x", 1.0)) is RateLimitedError
    assert type(http_error_for(503, "x")) is HttpError
    assert RateLimitedError(429).is_rate_limited() and RateLimitedError(429).is_retryable()
    assert FetchFailedError(500).is_retryable()


def test_fetch_failed_in_json_batch_item_is_typed():
    server = Server([ok(fixture("batch.json"))])
    items = server.client().batch(["пластиковые окна", "купить велосипед"]).send()
    assert isinstance(items[1].error, FetchFailedError)
    assert items[1].ok is False


def test_rate_limited_answer_is_typed(sleeps):
    server = Server([httpx.Response(429, text="slow down", headers={"Retry-After": "7"})] * 3)
    with pytest.raises(RateLimitedError) as caught:
        server.client().search("пицца").send()
    assert caught.value.status() == 429
    assert caught.value.retry_after() == 7
    assert caught.value.is_rate_limited()
    assert isinstance(caught.value, HttpError)
    assert sleeps == [7.0, 7.0]
