"""Models for the ``format=json`` answer, built from the API documentation.

The API adds new fields additively, so unknown fields are kept as-is
(``model_extra``) instead of being rejected.
"""

from __future__ import annotations

from datetime import datetime
from json import dumps
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .errors import ApiError, DecodeError


class _Model(BaseModel):
    model_config = ConfigDict(extra="allow")


class Sitelink(_Model):
    title: str | None = None
    url: str | None = None


class SearchResult(_Model):
    pos: int | None = None
    serp_pos: int | None = None
    domain: str | None = None
    url: str | None = None
    title: str | None = None
    text: str | None = None
    cache_url: str | None = None
    title_bolds: list[str] = Field(default_factory=list)
    text_bolds: list[str] = Field(default_factory=list)
    is_verified: bool | None = None
    is_main_page: bool | None = None
    is_featured: bool | None = None
    is_turbo: bool | None = None
    is_rich: bool | None = None
    is_infected: bool | None = None
    is_dynamic_place: bool | None = None
    is_filtered: bool | None = None
    is_duplicate: bool | None = None
    is_special: bool | None = None
    page: int | None = None
    sitelinks: list[Sitelink] = Field(default_factory=list)
    path: str | None = None
    price: str | None = None
    meta: str | None = None
    pubdate: str | None = None
    pubdate_date: datetime | None = None


class Ad(_Model):
    block: str | None = None
    pos: int | None = None
    serp_pos: int | None = None
    domain: str | None = None
    url: str | None = None
    title: str | None = None
    text: str | None = None
    is_dynamic_place: bool | None = None


class Product(_Model):
    title: str | None = None
    price: str | None = None
    shop: str | None = None


class WizardDetails(_Model):
    text: str | None = None
    sources: list[str] = Field(default_factory=list)
    products: list[Product] = Field(default_factory=list)


class Wizard(_Model):
    type: str | None = None
    side: str | None = None
    serp_pos: int | None = None
    display_name: str | None = None
    details: WizardDetails | None = None
    pos: int | None = None
    pos_incl_ads: int | None = None
    in_serp: bool | None = None


class Category(_Model):
    type: str | None = None
    side: str | None = None
    serp_pos: int | None = None
    display_name: str | None = None


class FootnoteRef(_Model):
    n: int
    url: str


class AiMeta(_Model):
    footnote_refs: list[FootnoteRef] = Field(default_factory=list)
    related: list[str] = Field(default_factory=list)
    feedback: list[str] = Field(default_factory=list)


class Misspell(_Model):
    source: str | None = None
    source_query: str | None = None
    fixed: str | None = None
    not_found: list[str] = Field(default_factory=list)
    message: str | None = None


class SearchResponse(_Model):
    word: str | None = None
    position: int = 0
    index_size: int | None = None
    results_count: int | None = None
    first_page_organic: int | None = None
    ads_count: int | None = None
    wizards_count: int | None = None
    categories_count: int | None = None
    pages_fetched: int | None = None
    easter_egg: str | None = None
    related_queries: list[str] = Field(default_factory=list)
    results: list[SearchResult] = Field(default_factory=list)
    ads: list[Ad] = Field(default_factory=list)
    wizards: list[Wizard] = Field(default_factory=list)
    categories: list[Category] = Field(default_factory=list)
    ai_answer: str | None = None
    ai_meta: AiMeta | None = None
    ai_sources: list[str] = Field(default_factory=list)
    misspell: Misspell | None = None


class BatchItem(_Model):
    """One query of a batch: ``response`` on success, ``error`` when the SERP could not be fetched."""

    model_config = ConfigDict(extra="allow", arbitrary_types_allowed=True)

    query: str | None = None
    response: SearchResponse | None = None
    error: ApiError | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.response is not None


def validate(model: type[_Model], data: Any) -> Any:
    """Decode ``data`` with ``model``, turning validation failures into ``DecodeError``."""
    try:
        return model.model_validate(data)
    except ValueError as error:
        try:
            body: str = dumps(data, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            body = repr(data)
        raise DecodeError(str(error), body[:2000]) from error
