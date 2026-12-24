# xmlsearch-api

Python client for the [xmlsearch.online](https://xmlsearch.online/) Yandex SERP API: organic results with positions, ads, special blocks, Alisa answers and batch queries. Sync and async, built on `httpx` and `pydantic`.

## Install

```bash
pip install xmlsearch-api
```

or straight from git:

```bash
pip install "xmlsearch-api @ git+https://github.com/kubanoit-api/xmlsearch-api-python"
```

## Quick start

```python
from xmlsearch_api import Client, Device

client = Client("USER", "KEY")  # or set XMLSEARCH_USER / XMLSEARCH_KEY

serp = client.search("купить ноутбук").lr(213).device(Device.Desktop).send()
for hit in serp.results:
    print(hit.pos, hit.domain, hit.url)

top = client.search("купить ноутбук").top(30).pages(3).send()
xml = client.search("купить ноутбук").send_xml()
items = client.batch(["пластиковые окна", "купить велосипед"]).post().send()
client.health()
```

```python
import asyncio
from xmlsearch_api import AsyncClient

async def main():
    async with AsyncClient("USER", "KEY") as client:
        serp = await client.search("что такое seo").ai().send()
        print(serp.ai_answer)

asyncio.run(main())
```

`send()` decodes the answer into the models in `models` (built from the API documentation, not verified field by field against live answers; unknown fields are kept as-is). `send_json()` returns the raw JSON array, `send_xml()` the XML body as text. Every builder takes any extra parameter with `.param("tbs", "isz:l")`. A batch keeps the order of the queries; a query that could not be fetched gets `error` instead of `response`.

## Options

```python
Client(user, key, base_url=..., timeout=60, retries=2, http=...)
```

HTTP 429, 502, 503, API `code=500` and network timeouts are retried (`retries` sets how many times, `Retry-After` is honoured). `ai()` raises the request timeout to 180 s on its own.

## Errors

Every error subclasses `XmlSearchError`: `ApiError` (`code`, `message`) for `<error code="N">` and `error_code` in the body — raised as `UnauthorizedError` (100), `EmptyQueryError` (15) or `FetchFailedError` (500) for the known codes; `HttpError` (`status`) for non-2xx answers, `RateLimitedError` for 429; `TransportError`; `DecodeError`. `except ApiError` catches all the typed ones too. Code 500 means the limit was not spent — safe to repeat.

## Development

```bash
pip install -e . --group dev
pytest             # fixtures only, no network
pytest -m live     # needs XMLSEARCH_USER / XMLSEARCH_KEY, spends limits
```

## License

MIT
