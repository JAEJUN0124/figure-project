"""상품 규칙 가운데 API 테스트로 보기 어려운 것을 확인한다.

동시에 들어온 등록이 샵에 헛요청을 보내지 않는지, 오늘을 PC의 현지 날짜로 보는지.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from figurevault.errors import DuplicateItem, FetchFailed, InvalidValue, TrackingLimitReached
from figurevault.models import Item, ItemStatus
from figurevault.models.catalog import Catalog
from figurevault.services.page_parser import ProductInfo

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


def test_purchase_date_is_checked_against_the_local_date(session_factory) -> None:
    # UTC로는 11월 30일 16:00, 한국 시각으로는 12월 1일 01:00.
    now = datetime(2026, 11, 30, 16, 0, tzinfo=UTC)
    catalog = Catalog(session_factory, SlowFetcher(), now=lambda: now, local_tz=KST)
    item_id = owned_item(session_factory)

    state = catalog.update(item_id, purchase_price=1000, purchase_date=date(2026, 12, 1))
    assert state.item.purchase_date == date(2026, 12, 1)

    with pytest.raises(InvalidValue):
        catalog.update(item_id, purchase_date=date(2026, 12, 2))
    assert catalog.get(item_id).state.item.purchase_date == date(2026, 12, 1)


def test_this_year_is_the_local_year(session_factory) -> None:
    # UTC로는 2026년 12월 31일 16:00, 한국 시각으로는 2027년 1월 1일 01:00.
    now = datetime(2026, 12, 31, 16, 0, tzinfo=UTC)
    catalog = Catalog(session_factory, SlowFetcher(), now=lambda: now, local_tz=KST)
    catalog.update(
        owned_item(session_factory, 700_001), purchase_price=5000, purchase_date=date(2026, 12, 31)
    )
    catalog.update(
        owned_item(session_factory, 700_002), purchase_price=3000, purchase_date=date(2027, 1, 1)
    )

    overview = catalog.overview()

    assert overview.owned_amount == 8000
    assert overview.owned_this_year_amount == 3000
    assert [(year.year, year.amount, year.count) for year in overview.spending] == [
        (2027, 3000, 1),
        (2026, 5000, 1),
    ]
