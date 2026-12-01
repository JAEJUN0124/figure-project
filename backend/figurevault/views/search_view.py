"""검색 결과의 응답 모양 (docs/api.md 2.5)."""

from __future__ import annotations

from pydantic import BaseModel

from figurevault.models.catalog import SearchOutcome
from figurevault.services.shop_url import build_product_url


class SearchResultView(BaseModel):
    product_no: int
    name: str
    image_url: str | None
    price: int | None
    shop_url: str
    registered: bool


class SearchView(BaseModel):
    keyword: str
    total: int | None
    results: list[SearchResultView]


def render_search(outcome: SearchOutcome) -> SearchView:
    return SearchView(
        keyword=outcome.keyword,
        total=outcome.total,
        results=[
            SearchResultView(
                product_no=result.hit.product_no,
                name=result.hit.name,
                image_url=result.hit.image_url,
                price=result.hit.price,
                shop_url=build_product_url(result.hit.product_no),
                registered=result.registered,
            )
            for result in outcome.results
        ],
    )
