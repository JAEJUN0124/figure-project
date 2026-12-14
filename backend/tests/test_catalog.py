"""상품 규칙 가운데 API 테스트로 보기 어려운 것을 확인한다.

동시에 들어온 등록이 샵에 헛요청을 보내지 않는지, 오늘을 PC의 현지 날짜로 보는지,
7일 전의 값을 어느 기록에서 읽는지.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from figurevault.errors import DuplicateItem, FetchFailed, InvalidValue, TrackingLimitReached
from figurevault.models import Item, ItemStatus, PriceSnapshot
from figurevault.models.catalog import Catalog
from figurevault.services.page_parser import ProductInfo
from tests.conftest import START, FakeClock

URL = "https://maniahouse.co.kr/product/detail.html?product_no={}"


class SlowFetcher:
    """샵 응답을 기다리는 동안 다른 등록이 들어올 틈을 준다."""

    def __init__(self) -> None:
        self.calls: list[int] = []
        self.error: Exception | None = None

    async def fetch_product(self, product_no: int, *, by_user: bool = False) -> ProductInfo:
        self.calls.append(product_no)
        await asyncio.sleep(0.01)
        if self.error is not None:
            raise self.error
        return ProductInfo(
            product_no=product_no,
            name=f"상품 {product_no}",
            image_url=None,
            price=1000,
            sold_out=False,
        )

    def halted(self) -> bool:
        return False


def add_tracked_items(session_factory, how_many: int) -> None:
    with session_factory() as session:
        session.add_all(
            Item(
                product_no=900_000 + n,
                name=f"채우기 {n}",
                status=ItemStatus.WISHLIST,
                tracking=True,
                consecutive_failures=0,
                created_at=datetime(2026, 11, 1, tzinfo=UTC),
            )
            for n in range(how_many)
        )
        session.commit()


def register_together(catalog: Catalog, product_numbers: list[int]) -> list:
    async def run() -> list:
        return await asyncio.gather(
            *(catalog.register(URL.format(n)) for n in product_numbers), return_exceptions=True
        )

    return asyncio.run(run())


def test_same_product_submitted_twice_asks_the_shop_once(session_factory) -> None:
    fetcher = SlowFetcher()
    catalog = Catalog(session_factory, fetcher)

    results = register_together(catalog, [1001, 1001, 1001])

    assert fetcher.calls == [1001]
    assert sum(isinstance(result, DuplicateItem) for result in results) == 2
    assert len(catalog.list_items()) == 1


def test_registrations_past_the_limit_do_not_ask_the_shop(session_factory) -> None:
    add_tracked_items(session_factory, 49)
    fetcher = SlowFetcher()
    catalog = Catalog(session_factory, fetcher)

    results = register_together(catalog, [1001, 1002, 1003])

    assert fetcher.calls == [1001]
    assert sum(isinstance(result, TrackingLimitReached) for result in results) == 2
    assert catalog.tracked_count() == 50


def test_different_products_within_the_limit_all_register(session_factory) -> None:
    add_tracked_items(session_factory, 47)
    fetcher = SlowFetcher()
    catalog = Catalog(session_factory, fetcher)

    results = register_together(catalog, [1001, 1002, 1003])

    assert sorted(fetcher.calls) == [1001, 1002, 1003]
    assert not any(isinstance(result, Exception) for result in results)
    assert catalog.tracked_count() == 50


def test_failed_registration_frees_its_place(session_factory) -> None:
    add_tracked_items(session_factory, 49)
    fetcher = SlowFetcher()
    catalog = Catalog(session_factory, fetcher)

    fetcher.error = FetchFailed()
    assert isinstance(register_together(catalog, [1001])[0], FetchFailed)

    fetcher.error = None
    assert not isinstance(register_together(catalog, [1001])[0], Exception)
    assert fetcher.calls == [1001, 1001]


def test_cannot_turn_tracking_on_into_a_place_held_by_a_registration(session_factory) -> None:
    add_tracked_items(session_factory, 49)
    with session_factory() as session:
        paused = Item(
            product_no=800_000,
            name="추적 꺼 둔 상품",
            status=ItemStatus.OWNED,
            tracking=False,
            consecutive_failures=0,
            created_at=datetime(2026, 11, 1, tzinfo=UTC),
        )
        session.add(paused)
        session.commit()
        paused_id = paused.id
    catalog = Catalog(session_factory, SlowFetcher())

    async def run() -> list:
        registering = asyncio.create_task(catalog.register(URL.format(1001)))
        await asyncio.sleep(0)
        try:
            catalog.update(paused_id, tracking=True)
            outcome: object = "켜짐"
        except TrackingLimitReached as exc:
            outcome = exc
        return [await registering, outcome]

    registered, outcome = asyncio.run(run())

    assert registered.item.product_no == 1001
    assert isinstance(outcome, TrackingLimitReached)
    assert catalog.tracked_count() == 50


# --- 오늘은 PC의 현지 날짜다 ---

KST = timezone(timedelta(hours=9))


def owned_item(session_factory, product_no: int = 700_000) -> int:
    with session_factory() as session:
        item = Item(
            product_no=product_no,
            name="산 상품",
            status=ItemStatus.OWNED,
            tracking=False,
            consecutive_failures=0,
            created_at=datetime(2026, 11, 1, tzinfo=UTC),
        )
        session.add(item)
        session.commit()
        return item.id


def test_payment_date_is_checked_against_the_local_date(session_factory) -> None:
    # UTC로는 11월 30일 16:00, 한국 시각으로는 12월 1일 01:00.
    now = datetime(2026, 11, 30, 16, 0, tzinfo=UTC)
    catalog = Catalog(session_factory, SlowFetcher(), now=lambda: now, local_tz=KST)
    item_id = owned_item(session_factory)

    # 한국의 오늘(12월 1일)은 받고 내일은 받지 않는다.
    result = catalog.add_purchase(item_id, amount=1000, paid_on=date(2026, 12, 1))
    assert [purchase.paid_on for purchase in result.purchases] == [date(2026, 12, 1)]

    with pytest.raises(InvalidValue):
        catalog.add_purchase(item_id, amount=1000, paid_on=date(2026, 12, 2))
    detail = catalog.get(item_id)
    assert [purchase.paid_on for purchase in detail.purchases] == [date(2026, 12, 1)]
    assert detail.state.paid_amount == 1000


def test_tomorrow_in_utc_is_refused_while_the_local_date_is_still_today(session_factory) -> None:
    # UTC로는 12월 1일 02:00, 뉴욕 시각으로는 11월 30일 21:00.
    now = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)
    new_york = timezone(timedelta(hours=-5))
    catalog = Catalog(session_factory, SlowFetcher(), now=lambda: now, local_tz=new_york)
    item_id = owned_item(session_factory)

    with pytest.raises(InvalidValue):
        catalog.add_purchase(item_id, amount=1000, paid_on=date(2026, 12, 1))
    catalog.add_purchase(item_id, amount=1000, paid_on=date(2026, 11, 30))

    assert [purchase.paid_on for purchase in catalog.get(item_id).purchases] == [date(2026, 11, 30)]


def test_this_year_is_the_local_year(session_factory) -> None:
    # UTC로는 2026년 12월 31일 16:00, 한국 시각으로는 2027년 1월 1일 01:00.
    now = datetime(2026, 12, 31, 16, 0, tzinfo=UTC)
    catalog = Catalog(session_factory, SlowFetcher(), now=lambda: now, local_tz=KST)
    catalog.add_purchase(
        owned_item(session_factory, 700_001), amount=5000, paid_on=date(2026, 12, 31)
    )
    catalog.add_purchase(
        owned_item(session_factory, 700_002), amount=3000, paid_on=date(2027, 1, 1)
    )

    overview = catalog.overview()

    assert overview.owned_amount == 8000
    assert overview.owned_this_year_amount == 3000
    assert [(year.year, year.amount, year.count) for year in overview.spending] == [
        (2027, 3000, 1),
        (2026, 5000, 1),
    ]


# --- 7일 전의 값 ---


def item_with_history(
    session_factory, records: list[tuple[datetime, int, bool]], product_no: int = 600_000
) -> int:
    """가격 기록이 있는 상품.

    `records`는 (수집한 시각, 가격, 품절 여부)이고 오래된 것부터 적는다.
    """
    with session_factory() as session:
        item = Item(
            product_no=product_no,
            name="지켜보는 상품",
            status=ItemStatus.WISHLIST,
            tracking=True,
            consecutive_failures=0,
            created_at=records[0][0] if records else START,
        )
        session.add(item)
        session.flush()
        session.add_all(
            PriceSnapshot(item_id=item.id, fetched_at=fetched_at, price=price, sold_out=sold_out)
            for fetched_at, price, sold_out in records
        )
        session.commit()
        return item.id


def week_ago(catalog: Catalog, item_id: int) -> tuple[int | None, bool | None]:
    state = catalog.get(item_id).state
    return state.week_ago_price, state.week_ago_sold_out


def test_week_ago_is_the_last_record_up_to_168_hours_back(
    session_factory, clock: FakeClock
) -> None:
    catalog = Catalog(session_factory, SlowFetcher(), now=clock.now, local_tz=UTC)
    item_id = item_with_history(
        session_factory,
        [
            (START - timedelta(days=10), 100_000, False),
            (START - timedelta(hours=168), 90_000, True),
            (START - timedelta(hours=168) + timedelta(seconds=1), 80_000, False),
            (START - timedelta(days=1), 70_000, True),
        ],
    )

    # 꼭 168시간 전의 기록까지가 "7일 전까지"다. 그보다 1초 늦은 기록은 아직 아니다.
    assert week_ago(catalog, item_id) == (90_000, True)
    state = catalog.get(item_id).state
    assert (state.first_price, state.first_sold_out) == (100_000, False)
    assert (state.price, state.sold_out) == (70_000, True)

    # 시간이 흐르면 기준도 따라 움직인다.
    clock.advance(seconds=1)
    assert week_ago(catalog, item_id) == (80_000, False)
    clock.advance(days=6)
    assert week_ago(catalog, item_id) == (70_000, True)
    # 목록도 같은 값을 준다.
    [listed] = catalog.list_items()
    assert (listed.week_ago_price, listed.week_ago_sold_out) == (70_000, True)


def test_week_ago_falls_back_to_the_first_record(session_factory, clock: FakeClock) -> None:
    catalog = Catalog(session_factory, SlowFetcher(), now=clock.now, local_tz=UTC)
    item_id = item_with_history(
        session_factory,
        [
            (START - timedelta(hours=167, minutes=59), 100_000, True),
            (START - timedelta(days=3), 90_000, False),
            (START - timedelta(days=1), 80_000, False),
        ],
    )

    # 등록한 지 7일이 안 됐다. 7일 전까지의 기록이 없으므로 첫 값이다.
    assert week_ago(catalog, item_id) == (100_000, True)

    # 7일이 지나도 한동안은 첫 기록이 "7일 전까지의 마지막 기록"이다.
    clock.advance(minutes=1)
    assert week_ago(catalog, item_id) == (100_000, True)
    clock.advance(days=4)
    assert week_ago(catalog, item_id) == (90_000, False)


def test_week_ago_of_each_item_comes_from_its_own_records(
    session_factory, clock: FakeClock
) -> None:
    catalog = Catalog(session_factory, SlowFetcher(), now=clock.now, local_tz=UTC)
    old = item_with_history(
        session_factory,
        [(START - timedelta(days=9), 50_000, False), (START - timedelta(days=2), 40_000, True)],
        product_no=600_001,
    )
    young = item_with_history(
        session_factory,
        [(START - timedelta(days=2), 30_000, True), (START - timedelta(days=1), 20_000, False)],
        product_no=600_002,
    )
    empty = item_with_history(session_factory, [], product_no=600_003)

    assert week_ago(catalog, old) == (50_000, False)
    assert week_ago(catalog, young) == (30_000, True)
    assert week_ago(catalog, empty) == (None, None)
    state = catalog.get(empty).state
    assert (state.first_price, state.first_sold_out, state.price) == (None, None, None)
