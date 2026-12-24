from datetime import datetime, timezone, timedelta

import pytest

from xmlsearch_api import (
    AI_REQUEST_TIMEOUT,
    ApiError,
    DecodeError,
    Device,
    UnauthorizedError,
    SearchResponse,
)

from support import Server, fixture, ok, status, xml


def test_search_sends_parameters_and_decodes_all_fields():
    server = Server([ok(fixture("search.json"))])
    serp = (
        server.client()
        .search("что такое seo")
        .lr(54)
        .device(Device.Desktop)
        .page(1)
        .related(False)
        .ai_links(True)
        .top(30)
        .pages(3)
        .blocked(True)
        .param("custom", "x")
        .send()
    )
    request = server.recorded[0]
    assert request.method == "GET"
    assert request.url.path == "/search_yandex/xml"
    q = server.recorded.query
    assert q("user") == "user"
    assert q("key") == "secret"
    assert q("query") == "что такое seo"
    assert q("lr") == "54"
    assert q("device") == "desktop"
    assert q("page") == "1"
    assert q("related") == "0"
    assert q("ai_links") == "1"
    assert q("top") == "30"
    assert q("pages") == "3"
    assert q("blocked") == "1"
    assert q("custom") == "x"
    assert q("format") == "json"
    assert server.recorded.timeout()["read"] == 60.0

    assert isinstance(serp, SearchResponse)
    assert serp.word == "что такое seo"
    assert serp.position == 0
    assert serp.index_size == 104_000_000
    assert serp.results_count == 9
    assert serp.first_page_organic == 9
    assert serp.ads_count == 13
    assert serp.wizards_count == 3
    assert serp.categories_count == 3
    assert serp.related_queries == ["что такое seo простыми словами", "seo это"]

    first = serp.results[0]
    assert first.pos == 1
    assert first.serp_pos == 9
    assert first.domain == "ru.wikipedia.org"
    assert first.url == "https://ru.wikipedia.org/wiki/Поисковая_оптимизация"
    assert first.title == "Поисковая оптимизация — Википедия"
    assert first.text == "<b>SEO</b> может генерировать…"
    assert first.cache_url == "https://yandexwebcache.net/yandbtm?text=…"
    assert first.title_bolds == []
    assert first.text_bolds == ["SEO"]
    assert first.is_verified is False
    assert first.is_main_page is False
    assert first.page is None
    assert first.sitelinks == []
    assert first.is_turbo is True and first.is_featured is False
    assert first.is_rich is False and first.is_infected is False
    assert first.is_dynamic_place is False and first.is_filtered is False
    assert first.is_duplicate is False and first.is_special is True
    second = serp.results[1]
    assert second.is_verified is True
    assert second.page == 0
    assert second.sitelinks[0].title == "Однокомнатные"
    assert second.sitelinks[1].url == "https://domclick.ru/novostroyki"
    assert second.path == "domclick.ru › arenda/kvartiry"
    assert second.price == "55 180 ₽"
    assert second.meta == "1 234 просмотра"
    assert second.pubdate == "7 часов назад"
    assert second.pubdate_date == datetime(2026, 9, 15, 15, 41, tzinfo=timezone(timedelta(hours=3)))

    ad = serp.ads[0]
    assert ad.block == "top"
    assert ad.pos == 1
    assert ad.serp_pos == 2
    assert ad.domain == "example.ru"
    assert ad.url == "https://example.ru/okna/"
    assert ad.title == "Окна от производителя"
    assert ad.text == "Заводские цены на пластиковые окна"
    assert serp.ads[1].url == ""
    assert ad.is_dynamic_place is False

    market = serp.wizards[0]
    assert market.type == "MARKET"
    assert market.side == "LEFT"
    assert market.serp_pos == 1
    assert market.display_name == "Маркет"
    product = market.details.products[0]
    assert product.title == "Диван-кровать «Жасмин»"
    assert product.price == "12 790"
    assert product.shop == "mnogomeb.ru"
    alice = serp.wizards[1]
    assert alice.type == "AI"
    assert alice.details.text == "<p>SEO (Search Engine Optimization) — это…</p>"
    assert alice.details.sources == ["https://a.ru/seo", "https://b.ru/seo"]
    assert (alice.pos, alice.pos_incl_ads, alice.in_serp) == (3, 7, True)

    assert [category.type for category in serp.categories] == ["MARKET", "IMAGES", "AI"]
    assert serp.categories[1].serp_pos == 12
    assert serp.categories[1].display_name == "Картинки"

    assert serp.ai_answer == "<p>SEO (Search Engine Optimization) — это…</p>"
    assert serp.ai_sources == ["https://a.ru/seo", "https://b.ru/seo"]
    assert serp.ai_meta.footnote_refs[0].n == 1
    assert serp.ai_meta.footnote_refs[1].url == "https://b.ru/seo"
    assert serp.ai_meta.related == ["как стать seo-специалистом"]
    assert serp.ai_meta.feedback == []
    assert serp.easter_egg is None

    assert serp.misspell.source == "yandex"
    assert serp.misspell.source_query == "что такое seo"
    assert serp.misspell.fixed == "что такое seo"
    assert serp.misspell.message == "Исправлена опечатка в слове «seoо»"
    assert serp.misspell.not_found == []

    assert serp.model_extra == {"future_field": {"kept": True}}
    assert serp.pages_fetched is None


def test_search_defaults_send_only_credentials_query_and_format():
    server = Server([ok(fixture("search.json"))])
    assert server.client().search("пицца").send().word == "что такое seo"
    request = server.recorded[0]
    assert sorted(request.url.params.keys()) == ["format", "key", "query", "user"]
    assert dict(request.url.params) == {"user": "user", "key": "secret", "query": "пицца", "format": "json"}


def test_search_send_json_returns_raw_answer():
    server = Server([ok(fixture("search.json"))])
    raw = server.client().search("пицца").send_json()
    assert isinstance(raw, list) and len(raw) == 1
    assert raw[0]["word"] == "что такое seo"
    assert raw[0]["future_field"] == {"kept": True}


def test_search_xml_returns_body_and_asks_for_xml():
    server = Server([xml(fixture("search.xml"))])
    body = server.client().search("пластиковые окна").lr(2).device("desktop").send_xml()
    assert body == fixture("search.xml")
    assert server.recorded.query("format") == "xml"
    assert server.recorded.query("lr") == "2"
    assert server.recorded.query("device") == "desktop"


def test_search_xml_error_is_reported():
    server = Server([xml(fixture("error.xml"))])
    with pytest.raises(ApiError) as caught:
        server.client().search("пицца").send_xml()
    error = caught.value
    assert error.code() == 100
    assert error.message == "wrong user or key"
    assert error.status() is None
    assert error.is_unauthorized()
    assert not error.is_retryable()
    assert str(error) == "100 wrong user or key"


def test_search_json_error_is_reported():
    server = Server([ok(fixture("error.json"))])
    with pytest.raises(UnauthorizedError) as caught:
        server.client().search("пицца").send()
    assert caught.value.code() == 100
    assert caught.value.is_unauthorized()


def test_search_xml_error_with_http_status_keeps_status():
    server = Server([status(403, fixture("error.xml"))])
    with pytest.raises(ApiError) as caught:
        server.client().search("пицца").send_xml()
    assert caught.value.code() == 100
    assert caught.value.status() == 403
    assert caught.value.is_unauthorized()


def test_ai_raises_timeout_unless_one_is_set():
    server = Server([ok(fixture("search.json")), ok(fixture("search.json")), ok(fixture("search.json"))])
    client = server.client()
    client.search("вопрос").ai().send()
    assert server.recorded[0].extensions["timeout"]["read"] == AI_REQUEST_TIMEOUT
    assert server.recorded.query("ai") == "1"
    client.search("вопрос").ai(False).send()
    assert server.recorded[1].extensions["timeout"]["read"] == 60.0
    assert server.recorded[1].url.params.get("ai") == "0"
    client.search("вопрос").ai().timeout(5).send()
    assert server.recorded[2].extensions["timeout"]["read"] == 5.0


def test_device_rejects_unknown_value():
    with pytest.raises(ValueError):
        Server([]).client().search("пицца").device("tablet")


def test_non_json_answer_is_a_decode_error():
    server = Server([ok("<html>maintenance</html>", "text/html")])
    with pytest.raises(DecodeError) as caught:
        server.client().search("пицца").send()
    assert caught.value.body == "non-JSON response"


def test_empty_json_array_is_a_decode_error():
    server = Server([ok("[]")])
    with pytest.raises(DecodeError, match="empty"):
        server.client().search("пицца").send()


def test_boolean_param_is_sent_as_flag():
    server = Server([ok(fixture("search.json"))])
    server.client().search("пицца").param("flag", True).param("other", False).send()
    assert server.recorded.query("flag") == "1"
    assert server.recorded.query("other") == "0"
