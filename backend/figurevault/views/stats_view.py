"""통계의 응답 모양 (docs/api.md 3.1)."""

from __future__ import annotations

from pydantic import BaseModel

from figurevault.config import DAILY_REQUEST_LIMIT, MAX_TRACKED_ITEMS
from figurevault.models.catalog import Overview, StatusTotal
from figurevault.models.item import ItemStatus
from figurevault.views.item_view import format_time


class StatusTotalView(BaseModel):
    count: int
    amount: int


class WantedView(BaseModel):
    """살 것: 위시리스트와 예약."""

    amount: int
    wishlist: StatusTotalView
    reserved: StatusTotalView


class OwnedView(BaseModel):
    """산 것: 보유. 구매금액은 구매 기록이 생기는 단계 3에서 더한다."""

    count: int


class CollectionView(BaseModel):
    tracked_count: int
    tracked_limit: int
    requests_today: int
    daily_limit: int
    paused_today: bool
    last_fetched_at: str | None


class StatsView(BaseModel):
    wanted: WantedView
    owned: OwnedView
    collection: CollectionView


def _total(total: StatusTotal) -> StatusTotalView:
    return StatusTotalView(count=total.count, amount=total.amount)


def render_stats(overview: Overview, *, requests_today: int, paused_today: bool) -> StatsView:
    wishlist = overview.by_status[ItemStatus.WISHLIST]
    reserved = overview.by_status[ItemStatus.RESERVED]
    return StatsView(
        wanted=WantedView(
            amount=wishlist.amount + reserved.amount,
            wishlist=_total(wishlist),
            reserved=_total(reserved),
        ),
        owned=OwnedView(count=overview.by_status[ItemStatus.OWNED].count),
        collection=CollectionView(
            tracked_count=overview.tracked_count,
            tracked_limit=MAX_TRACKED_ITEMS,
            requests_today=requests_today,
            daily_limit=DAILY_REQUEST_LIMIT,
            paused_today=paused_today,
            last_fetched_at=format_time(overview.last_fetched_at),
        ),
    )
