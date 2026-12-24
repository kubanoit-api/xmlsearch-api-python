"""Live checks against the real API. Skipped unless XMLSEARCH_USER and XMLSEARCH_KEY are set; every test spends limits."""

import asyncio
import os

import pytest

from xmlsearch_api import AsyncClient, ApiError, Client, Device

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not (os.environ.get("XMLSEARCH_USER") and os.environ.get("XMLSEARCH_KEY")), reason="needs XMLSEARCH_USER and XMLSEARCH_KEY"),
]

QUERY = "купить ноутбук"


def client() -> Client:
    return Client(
        base_url=os.environ.get("XMLSEARCH_BASE_URL") or "https://xmlsearch.online",
        retries=int(os.environ.get("XMLSEARCH_RETRIES", "2")),
    )


def test_live_health():
    with client() as c:
        assert c.health() is True


def test_live_search():
    with client() as c:
        serp = c.search(QUERY).lr(213).device(Device.Desktop).send()
    assert serp.word == QUERY
    assert serp.results
    assert all(result.domain and result.url for result in serp.results)
    assert serp.results[0].pos == 1
    print([f"{result.pos}. {result.domain}" for result in serp.results[:5]])
    print([category.type for category in serp.categories])


def test_live_search_top():
    with client() as c:
        serp = c.search(QUERY).device(Device.Mobile).top(20).pages(3).send()
    assert serp.results_count == len(serp.results) <= 20
    assert serp.pages_fetched >= 1
    assert {result.page for result in serp.results} == set(range(serp.pages_fetched))


def test_live_search_xml():
    with client() as c:
        body = c.search(QUERY).page(1).send_xml()
    assert body.lstrip().startswith("<?xml")
    assert "<yandexsearch" in body
    print(body[:500])


def test_live_search_alisa():
    with client() as c:
        serp = c.search("что такое seo").ai_links(True).blocked(True).related(False).send()
    assert serp.ai_answer is None or isinstance(serp.ai_answer, str)
    print((serp.ai_answer or "")[:300])


def test_live_batch_get():
    with client() as c:
        items = c.batch([QUERY, "ремонт холодильников", "пластиковые окна"]).device(Device.Mobile).send()
    assert len(items) == 3
    assert [item.query for item in items] == [QUERY, "ремонт холодильников", "пластиковые окна"]
    assert any(item.ok for item in items)
    print([(item.query, item.ok, len(item.response.results) if item.response else item.error) for item in items])


def test_live_batch_post():
    with client() as c:
        items = c.batch([QUERY, "пластиковые окна"]).post().send()
    assert len(items) == 2
    assert any(item.ok for item in items)


def test_live_batch_xml():
    with client() as c:
        body = c.batch([QUERY, "пластиковые окна"]).send_xml()
    assert "<batch" in body
    print(body[:500])


def test_live_wrong_key_is_unauthorized():
    with Client(os.environ["XMLSEARCH_USER"], "wrong-key", retries=0) as c:
        with pytest.raises(ApiError) as caught:
            c.search(QUERY).send()
    assert caught.value.is_unauthorized()


def test_live_async():
    async def scenario():
        async with AsyncClient() as c:
            assert await c.health() is True
            serp = await c.search(QUERY).send()
            items = await c.batch([QUERY, "пластиковые окна"]).post().send()
            return serp, items

    serp, items = asyncio.run(scenario())
    assert serp.results
    assert len(items) == 2
