"""상품 API (docs/api.md 2장)."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response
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

from figurevault.config import NAME_MAX_LENGTH, PURCHASE_PRICE_MAX, QUANTITY_MAX, QUANTITY_MIN
from figurevault.models.catalog import Catalog
from figurevault.models.item import ItemStatus
from figurevault.views.item_view import (
    ItemDetailView,
    ItemListView,
    ItemPurchasesView,
    ItemView,
    render_item,
    render_item_detail,
    render_item_list,
    render_item_purchases,
)

router = APIRouter(prefix="/items")

# 본문 크기를 묶어 두는 값이다. 주소 형식은 모델이 검증하고 invalid_url로 답한다.
_URL_FIELD_MAX = 10_000
_ID_MAX = 2**31 - 1
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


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
    quantity: Annotated[StrictInt, Field(ge=QUANTITY_MIN, le=QUANTITY_MAX)] | None = None

    @model_validator(mode="after")
    def _require_values(self) -> UpdateRequest:
        if not self.model_fields_set:
            raise ValueError("바꿀 값이 없음")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError("null은 받지 않음")
        return self


class PurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Annotated[StrictInt, Field(ge=0, le=PURCHASE_PRICE_MAX)]
    # 날짜의 범위(오늘까지)는 오늘이 언제인지 아는 모델이 검증한다.
    date: date

    @field_validator("date", mode="before")
    @classmethod
    def _date_only(cls, value: object) -> object:
        """`2026-11-03` 형식만 받는다. 시각이 붙은 값이나 숫자는 날짜로 읽지 않는다."""
        if not isinstance(value, str) or _DATE_PATTERN.fullmatch(value) is None:
            raise ValueError("날짜 형식이 아님")
        return value


def get_catalog(request: Request) -> Catalog:
    return request.app.state.catalog


CatalogDep = Annotated[Catalog, Depends(get_catalog)]
ItemId = Annotated[int, Path(ge=1, le=_ID_MAX)]


@router.get("")
async def list_items(catalog: CatalogDep) -> ItemListView:
    return render_item_list(catalog.list_items(), catalog.tracked_count())


@router.post("", status_code=201)
async def register_item(body: RegisterRequest, catalog: CatalogDep) -> ItemView:
    return render_item(await catalog.register(body.url))


@router.get("/{item_id}")
async def get_item(item_id: ItemId, catalog: CatalogDep) -> ItemDetailView:
    """상품 하나와 가격 기록, 결제 기록. 저장된 값만 읽고 샵에는 묻지 않는다."""
    return render_item_detail(catalog.get(item_id))


@router.patch("/{item_id}")
async def update_item(item_id: ItemId, body: UpdateRequest, catalog: CatalogDep) -> ItemView:
    # 보낸 속성만 넘긴다.
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    return render_item(catalog.update(item_id, **changes))


@router.delete("/{item_id}", status_code=204)
async def delete_item(item_id: ItemId, catalog: CatalogDep) -> Response:
    """상품과 그 상품의 가격 기록, 결제 기록을 지운다. 샵에는 요청을 보내지 않는다."""
    catalog.delete(item_id)
    return Response(status_code=204)


@router.post("/{item_id}/purchases", status_code=201)
async def add_purchase(
    item_id: ItemId, body: PurchaseRequest, catalog: CatalogDep
) -> ItemPurchasesView:
    result = catalog.add_purchase(item_id, amount=body.amount, paid_on=body.date)
    return render_item_purchases(result)


@router.delete("/{item_id}/purchases/{purchase_id}")
async def remove_purchase(
    item_id: ItemId,
    purchase_id: Annotated[int, Path(ge=1, le=_ID_MAX)],
    catalog: CatalogDep,
) -> ItemPurchasesView:
    return render_item_purchases(catalog.remove_purchase(item_id, purchase_id))
