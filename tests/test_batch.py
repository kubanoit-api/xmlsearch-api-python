import pytest

from xmlsearch_api import ApiError, BatchItem, Device

from support import Server, fixture, ok, xml

QUERIES = ["пластиковые окна", "купить велосипед", "ремонт холодильников"]


def test_batch_get_sends_repeated_query_and_decodes_in_order():
    server = Server([ok(fixture("batch.json"))])
    items = server.client().batch(QUERIES).lr(213).device(Device.Desktop).send()
    request = server.recorded[0]
    assert request.method == "GET"
    assert request.url.path == "/search_yandex/batch"
    assert server.recorded.queries("query") == QUERIES
    assert server.recorded.query("lr") == "213"
    assert server.recorded.query("device") == "desktop"
    assert server.recorded.query("format") == "json"
    assert request.content == b""

    assert [item.query for item in items] == QUERIES
    assert all(isinstance(item, BatchItem) for item in items)
    assert [item.ok for item in items] == [True, False, True]

    windows = items[0].response
    assert windows.results[0].domain == "www.mosokna.ru"
    assert windows.results[0].is_main_page is True
    assert windows.ads[0].block == "top"
    assert windows.wizards == []
    assert [category.type for category in windows.categories] == ["IMAGES"]
    assert windows.ai_answer is None
    assert windows.ai_sources == []

    failed = items[1]
    assert failed.response is None
    assert failed.error.code() == 500
    assert failed.error.message == "Не удалось снять выдачу"
    assert failed.error.is_fetch_failed()
    assert failed.error.is_retryable()

    fridges = items[2].response
    assert fridges.pages_fetched == 2
    assert [result.page for result in fridges.results] == [0, 0, 1]


def test_batch_post_sends_queries_in_body():
    server = Server([ok(fixture("batch.json"))])
    server.client().batch(QUERIES).lr(2).post().send()
    request = server.recorded[0]
    assert request.method == "POST"
    assert request.url.path == "/search_yandex/batch"
    assert server.recorded.queries("query") == []
    assert server.recorded.query("lr") == "2"
    assert server.recorded.query("user") == "user"
    assert server.recorded.query("key") == "secret"
    assert request.headers["content-type"] == "text/plain; charset=utf-8"
    assert request.content.decode("utf-8") == "\n".join(QUERIES)


def test_batch_xml_keeps_item_errors():
    server = Server([xml(fixture("batch.xml"))])
    body = server.client().batch(QUERIES).send_xml()
    assert body == fixture("batch.xml")
    assert '<error code="500">' in body
    assert server.recorded.query("format") == "xml"


def test_batch_send_json_returns_raw_answer():
    server = Server([ok(fixture("batch.json"))])
    raw = server.client().batch(QUERIES).send_json()
    assert [item["word"] for item in raw] == QUERIES
    assert raw[1]["error_code"] == 500


def test_batch_strips_queries_and_drops_empty_lines():
    server = Server([ok(fixture("batch.json"))])
    batch = server.client().batch(["  пластиковые окна\n", "", "   ", "купить велосипед\r\n"])
    assert batch.queries == ["пластиковые окна", "купить велосипед"]
    batch.send()
    assert server.recorded.queries("query") == ["пластиковые окна", "купить велосипед"]


def test_batch_rejects_a_string_and_an_empty_list():
    client = Server([]).client()
    with pytest.raises(TypeError):
        client.batch("пластиковые окна")
    with pytest.raises(ValueError):
        client.batch(["  ", ""])
    with pytest.raises(ValueError):
        client.batch([])


def test_batch_top_level_error_is_raised():
    server = Server([xml(fixture("error.xml"))])
    with pytest.raises(ApiError) as caught:
        server.client().batch(QUERIES).send_xml()
    assert caught.value.code() == 100
