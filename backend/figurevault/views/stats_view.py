"""통계의 응답 모양 (docs/api.md 3.3)."""

from __future__ import annotations

from pydantic import BaseModel

from figurevault.config import DAILY_REQUEST_LIMIT, MAX_TRACKED_ITEMS
from figurevault.models.catalog import Overview, StatusTotal
from figurevault.models.item import ItemStatus
from figurevault.views.item_view import ItemView, format_time, render_item


class StatusTotalView(BaseModel):
    count: int
    amount: int


class ReservedTotalView(BaseModel):
    """예약: `amount`는 낸 돈을 뺀 남은 금액이다."""

    count: int
    amount: int
    paid_amount: int


class WantedView(BaseModel):
    """살 것: 위시리스트와 예약. 개수는 수량을 더한 값이다."""

    amount: int
    # 등록 때 대비 변동에 수량을 곱해 더한 값. 내렸으면 음수다.
    change: int
    wishlist: StatusTotalView
    reserved: ReservedTotalView


class OwnedView(BaseModel):
    """산 것: `count`는 보유 수량, 금액은 예약과 보유 상품의 결제 기록을 더한 값이다."""

    count: int
    amount: int
    this_year_amount: int


class YearSpendingView(BaseModel):
    year: int
    amount: int
    count: int
    # 1월부터 12월까지 낸 돈 12개.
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
    # 살 것 가운데 등록 때나 7일 전과 견줘 가격이 다르거나 품절·재입고인 상품.
    changed_items: list[ItemView]
    # 연도별 지출. 결제가 있는 해만 있고 최근 해가 앞에 온다.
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
            reserved=ReservedTotalView(
                count=reserved.count, amount=reserved.amount, paid_amount=reserved.paid_amount
            ),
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
