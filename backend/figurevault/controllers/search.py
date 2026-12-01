"""검색 API (docs/api.md 2.5).

샵에 요청을 보내는 동작이라 GET이 아닌 POST로 받는다. 다른 사이트가 사용자의 브라우저로
이 주소를 불러 하루 요청 상한을 써 버리지 못하게, 보호 미들웨어의 Origin 검사를 거치게 한다.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, StringConstraints

from figurevault.config import SEARCH_KEYWORD_MAX_LENGTH
from figurevault.controllers.items import CatalogDep
from figurevault.views.search_view import SearchView, render_search

router = APIRouter(prefix="/search")


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keyword: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=SEARCH_KEYWORD_MAX_LENGTH
        ),
    ]


@router.post("")
async def search_products(body: SearchRequest, catalog: CatalogDep) -> SearchView:
    return render_search(await catalog.search(body.keyword))
