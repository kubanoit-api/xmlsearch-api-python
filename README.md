# xmlsearch-api

Python client for the [xmlsearch.online](https://xmlsearch.online/) Yandex SERP API: organic results, ads, special blocks, Alisa answers and batch queries. Sync and async, built on `httpx` and `pydantic`.

## Install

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

items = client.batch(["пластиковые окна", "купить велосипед"]).post().send()
xml = client.search("купить ноутбук").send_xml()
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

`send()` decodes into the models in `models`, `send_json()` returns the raw array, `send_xml()` the XML body. Every builder takes extra parameters with `.param()`.

## Errors

`ApiError` (`code`, `message`) for API errors — `UnauthorizedError` (100), `FetchFailedError` (500, the limit is not spent) — `HttpError` for non-2xx answers, `TransportError`, `DecodeError`. 429, 502, 503, code 500 and timeouts are retried.

## Development

```bash
pip install -e . --group dev && pytest
```

## License

MIT
