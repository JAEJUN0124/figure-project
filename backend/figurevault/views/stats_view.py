"""통계의 응답 모양 (docs/api.md 3.1)."""

from __future__ import annotations

from pydantic import BaseModel

from figurevault.config import DAILY_REQUEST_LIMIT, MAX_TRACKED_ITEMS
from figurevault.models.catalog import Overview, StatusTotal
from figurevault.models.item import ItemStatus
from figurevault.views.item_view import ItemView, format_time, render_item


class StatusTotalView(BaseModel):
    count: int
    amount: int


class WantedView(BaseModel):
    """살 것: 위시리스트와 예약."""

    amount: int
    # 등록 때 대비 변동을 더한 값. 내렸으면 음수다.
    change: int
    wishlist: StatusTotalView
    reserved: StatusTotalView


class OwnedView(BaseModel):
    """산 것: 보유. 구매금액을 적지 않은 상품은 개수에만 들어간다."""

    count: int
    amount: int
    this_year_amount: int


class YearSpendingView(BaseModel):
    year: int
    amount: int
    count: int
    # 1월부터 12월까지의 구매금액 12개.
    months: list[int]


class CollectionView(BaseModel):
    tracked_count: int
    tracked_limit: int
    requests_today: int
    daily_limit: int
    paused_today: bool
    halted: bool
    stale_count: int
    failed_count: int
    last_fetched_at: str | None


class StatsView(BaseModel):
    wanted: WantedView
    owned: OwnedView
    # 살 것 가운데 가격이 등록 때와 다르거나 품절인 상품.
    changed_items: list[ItemView]
    # 연도별 지출. 구매가 있는 해만 있고 최근 해가 앞에 온다.
    spending: list[YearSpendingView]
    collection: CollectionView


def _total(total: StatusTotal) -> StatusTotalView:
    return StatusTotalView(count=total.count, amount=total.amount)


def render_stats(
    overview: Overview, *, requests_today: int, paused_today: bool, halted: bool
) -> StatsView:
    wishlist = overview.by_status[ItemStatus.WISHLIST]
    reserved = overview.by_status[ItemStatus.RESERVED]
    return StatsView(
        wanted=WantedView(
            amount=wishlist.amount + reserved.amount,
            change=overview.wanted_change,
            wishlist=_total(wishlist),
            reserved=_total(reserved),
        ),
        owned=OwnedView(
            count=overview.by_status[ItemStatus.OWNED].count,
            amount=overview.owned_amount,
            this_year_amount=overview.owned_this_year_amount,
        ),
        changed_items=[render_item(state) for state in overview.changed],
        spending=[
            YearSpendingView(
                year=year.year, amount=year.amount, count=year.count, months=list(year.months)
            )
            for year in overview.spending
        ],
        collection=CollectionView(
            tracked_count=overview.tracked_count,
            tracked_limit=MAX_TRACKED_ITEMS,
            requests_today=requests_today,
            daily_limit=DAILY_REQUEST_LIMIT,
            paused_today=paused_today,
            halted=halted,
            stale_count=overview.stale_count,
            failed_count=overview.failed_count,
            last_fetched_at=format_time(overview.last_fetched_at),
        ),
    )
