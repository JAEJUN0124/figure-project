"""상품 API (docs/api.md 2장)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from figurevault.config import NAME_MAX_LENGTH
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

    @model_validator(mode="after")
    def _require_values(self) -> UpdateRequest:
        if not self.model_fields_set:
            raise ValueError("바꿀 값이 없음")
        if any(getattr(self, name) is None for name in self.model_fields_set):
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
    state = catalog.update(item_id, name=body.name, status=body.status, tracking=body.tracking)
    return render_item(state)
