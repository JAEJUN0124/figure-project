"""상품 API (docs/api.md 2장)."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)

from figurevault.config import NAME_MAX_LENGTH, PURCHASE_PRICE_MAX
from figurevault.models.catalog import Catalog
from figurevault.models.item import ItemStatus
from figurevault.views.item_view import (
    ItemDetailView,
    ItemListView,
    ItemView,
    render_item,
    render_item_detail,
    render_item_list,
)

router = APIRouter(prefix="/items")

# 본문 크기를 묶어 두는 값이다. 주소 형식은 모델이 검증하고 invalid_url로 답한다.
_URL_FIELD_MAX = 10_000
_ID_MAX = 2**31 - 1
_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
# null을 보내 지울 수 있는 속성. 나머지 속성의 null은 받지 않는다.
_CLEARABLE = frozenset({"purchase_price", "purchase_date"})


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=_URL_FIELD_MAX)


class UpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX_LENGTH),
        ]
        | None
    ) = None
    status: ItemStatus | None = None
    tracking: StrictBool | None = None
    purchase_price: Annotated[StrictInt, Field(ge=0, le=PURCHASE_PRICE_MAX)] | None = None
    # 날짜의 범위(오늘까지)는 오늘이 언제인지 아는 모델이 검증한다.
    purchase_date: date | None = None

    @field_validator("purchase_date", mode="before")
    @classmethod
    def _date_only(cls, value: object) -> object:
        """`2026-11-03` 형식만 받는다. 시각이 붙은 값이나 숫자는 날짜로 읽지 않는다."""
        if value is None:
            return None
        if not isinstance(value, str) or _DATE_PATTERN.fullmatch(value) is None:
            raise ValueError("날짜 형식이 아님")
        return value

    @model_validator(mode="after")
    def _require_values(self) -> UpdateRequest:
        if not self.model_fields_set:
            raise ValueError("바꿀 값이 없음")
        for name in self.model_fields_set - _CLEARABLE:
            if getattr(self, name) is None:
                raise ValueError("null은 받지 않음")
        return self


def get_catalog(request: Request) -> Catalog:
    return request.app.state.catalog


CatalogDep = Annotated[Catalog, Depends(get_catalog)]


@router.get("")
async def list_items(catalog: CatalogDep) -> ItemListView:
    return render_item_list(catalog.list_items(), catalog.tracked_count())


@router.post("", status_code=201)
async def register_item(body: RegisterRequest, catalog: CatalogDep) -> ItemView:
    return render_item(await catalog.register(body.url))


@router.get("/{item_id}")
async def get_item(
    item_id: Annotated[int, Path(ge=1, le=_ID_MAX)], catalog: CatalogDep
) -> ItemDetailView:
    """상품 하나와 가격 기록. 저장된 값만 읽고 샵에는 묻지 않는다."""
    return render_item_detail(catalog.get(item_id))


@router.patch("/{item_id}")
async def update_item(
    item_id: Annotated[int, Path(ge=1, le=_ID_MAX)],
    body: UpdateRequest,
    catalog: CatalogDep,
) -> ItemView:
    # 보낸 속성만 넘긴다. 구매 기록은 null이 지운다는 뜻이라 보내지 않은 것과 구분한다.
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    return render_item(catalog.update(item_id, **changes))
