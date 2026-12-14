"""상품과 목록의 응답 모양 (docs/api.md 2장)."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel

from figurevault.config import MAX_TRACKED_ITEMS
from figurevault.models.catalog import ItemDetail, ItemPurchases, ItemState
from figurevault.models.item import DataStatus, ItemStatus
from figurevault.models.purchase import Purchase
from figurevault.services.shop_url import build_product_url


class ItemView(BaseModel):
    id: int
    product_no: int
    name: str
    image_url: str | None
    shop_url: str
    status: ItemStatus
    tracking: bool
    price: int | None
    sold_out: bool | None
    first_price: int | None
    first_sold_out: bool | None
    week_ago_price: int | None
    week_ago_sold_out: bool | None
    lowest_price: int | None
    data_status: DataStatus
    quantity: int
    paid_amount: int
    last_fetched_at: str | None
    created_at: str


class SnapshotView(BaseModel):
    fetched_at: str
    price: int
    sold_out: bool


class PurchaseView(BaseModel):
    id: int
    amount: int
    date: str


class ItemDetailView(BaseModel):
    item: ItemView
    history: list[SnapshotView]
    purchases: list[PurchaseView]


class ItemPurchasesView(BaseModel):
    item: ItemView
    purchases: list[PurchaseView]


class ItemListView(BaseModel):
    items: list[ItemView]
    tracked_count: int
    tracked_limit: int


def format_time(value: datetime | None) -> str | None:
    """UTC 기준 ISO 8601. 예: 2026-11-30T04:00:12Z"""
    if value is None:
        return None
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def render_item(state: ItemState) -> ItemView:
    item = state.item
    return ItemView(
        id=item.id,
        product_no=item.product_no,
        name=item.name,
        image_url=item.image_url,
        shop_url=build_product_url(item.product_no),
        status=item.status,
        tracking=item.tracking,
        price=state.price,
        sold_out=state.sold_out,
        first_price=state.first_price,
        first_sold_out=state.first_sold_out,
        week_ago_price=state.week_ago_price,
        week_ago_sold_out=state.week_ago_sold_out,
        lowest_price=state.lowest_price,
        data_status=state.data_status,
        quantity=item.quantity,
        paid_amount=state.paid_amount,
        last_fetched_at=format_time(item.last_fetch_success_at),
        created_at=format_time(item.created_at) or "",
    )


def _render_purchases(purchases: list[Purchase]) -> list[PurchaseView]:
    return [
        PurchaseView(id=purchase.id, amount=purchase.amount, date=purchase.paid_on.isoformat())
        for purchase in purchases
    ]


def render_item_purchases(result: ItemPurchases) -> ItemPurchasesView:
    return ItemPurchasesView(
        item=render_item(result.state), purchases=_render_purchases(result.purchases)
    )


def render_item_detail(detail: ItemDetail) -> ItemDetailView:
    return ItemDetailView(
        item=render_item(detail.state),
        history=[
            SnapshotView(
                fetched_at=format_time(snapshot.fetched_at) or "",
                price=snapshot.price,
                sold_out=snapshot.sold_out,
            )
            for snapshot in detail.history
        ],
        purchases=_render_purchases(detail.purchases),
    )


def render_item_list(states: list[ItemState], tracked_count: int) -> ItemListView:
    return ItemListView(
        items=[render_item(state) for state in states],
        tracked_count=tracked_count,
        tracked_limit=MAX_TRACKED_ITEMS,
    )
