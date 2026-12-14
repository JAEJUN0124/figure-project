"""하루 1회 수집(기획서 F-03, 5.2)을 확인한다.

샵 응답은 가짜 전송 계층이 대신하고, 시계와 대기 함수는 FakeClock으로 바꿔 끼운다.
실제 수집기를 끼워 요청 간격, 거절 응답 뒤의 중지까지 함께 본다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from figurevault.errors import CollectionHalted, FetchFailed, ShopRefused
from figurevault.models import DataStatus, FetchLog, Item, ItemStatus, PriceSnapshot
from figurevault.models.catalog import Catalog
from figurevault.models.collection import CollectionRun, PriceCollection, PriceEvent
from figurevault.services.page_parser import ProductInfo
from tests.conftest import START, FakeClock, Shop, make_fetcher
from tests.pages import IN_STOCK, OUT_OF_STOCK, product_page

URL = "https://maniahouse.co.kr/product/detail.html?product_no={}"
KST = timezone(timedelta(hours=9))
# 시작 시각(03:00)은 수집 시각 전이다. 테스트는 필요한 시각으로 옮겨 놓고 시작한다.
DAY = datetime(2026, 11, 30, tzinfo=UTC)


def at(clock: FakeClock, moment: datetime) -> None:
    """그 시각이 될 때까지 시간이 흐른다."""
    clock.advance(seconds=(moment - clock.now()).total_seconds())


def day(n: int, hour: int = 4, minute: int = 0) -> datetime:
    """시작한 날로부터 n일째의 그 시각."""
    return DAY + timedelta(days=n, hours=hour, minutes=minute)


def add_item(
    session_factory,
    product_no: int,
    *,
    tracking: bool = True,
    attempted_at: datetime | None = None,
    status: ItemStatus = ItemStatus.WISHLIST,
) -> int:
    with session_factory() as session:
        item = Item(
            product_no=product_no,
            name=f"상품 {product_no}",
            status=status,
            tracking=tracking,
            last_fetch_success_at=attempted_at,
            last_fetch_attempt_at=attempted_at,
            consecutive_failures=0,
            created_at=START - timedelta(days=30),
        )
        session.add(item)
        session.commit()
        return item.id


def stored(session_factory, item_id: int) -> Item:
    with session_factory() as session:
        return session.get(Item, item_id)


def prices(session_factory, item_id: int) -> list[int]:
    with session_factory() as session:
        query = select(PriceSnapshot.price).where(PriceSnapshot.item_id == item_id)
        return list(session.scalars(query.order_by(PriceSnapshot.id)))


def add_snapshot(
    session_factory,
    item_id: int,
    price: int,
    *,
    sold_out: bool = False,
    fetched_at: datetime | None = None,
) -> None:
    """앞서 수집해 둔 가격 기록을 하나 넣는다. 시각을 적지 않으면 시작한 날의 하루 전이다."""
    with session_factory() as session:
        session.add(
            PriceSnapshot(
                item_id=item_id, fetched_at=fetched_at or day(-1), price=price, sold_out=sold_out
            )
        )
        session.commit()


def answer(shop: Shop, product_no: int, price: int, *, sold_out: bool = False) -> None:
    """샵이 다음 요청에 그 가격과 품절 여부의 상품 페이지로 답한다."""
    availability = OUT_OF_STOCK if sold_out else IN_STOCK
    page = product_page(product_no, price=price, availability=availability)
    shop.responses.append(httpx.Response(200, text=page))


def requested(shop: Shop) -> list[int]:
    return [int(request.url.params["product_no"]) for request in shop.requests]


def refuse(shop: Shop, status: int = 429) -> None:
    shop.responses.append(httpx.Response(status))


class Tool:
    """수집기, 상품 규칙, 수집 규칙을 실행할 때와 같이 묶는다."""

    def __init__(self, session_factory, clock: FakeClock, shop: Shop, tz=UTC) -> None:
        self.fetcher = make_fetcher(session_factory, clock, shop, tz=tz)
        self.catalog = Catalog(session_factory, self.fetcher, now=clock.now)
        self.collection = PriceCollection(
            session_factory, self.fetcher, now=clock.now, monotonic=clock.monotonic, local_tz=tz
        )

    def collect(self) -> CollectionRun:
        return asyncio.run(self.collection.collect_due())

    def status_of(self, item_id: int) -> DataStatus:
        return self.catalog.get(item_id).state.data_status


@pytest.fixture
def tool(session_factory, clock: FakeClock, shop: Shop) -> Tool:
    return Tool(session_factory, clock, shop)


# --- 언제 수집하는가 ---


def test_nothing_is_collected_before_four(session_factory, clock, shop, tool: Tool) -> None:
    add_item(session_factory, 1001, attempted_at=day(-1))

    at(clock, day(0, 3, 59))
    assert tool.collection.due_items() == []
    assert tool.collect() == CollectionRun()
    assert shop.requests == []

    at(clock, day(0, 4, 0))
    assert tool.collect() == CollectionRun(collected=1)
    assert requested(shop) == [1001]


def test_each_tracked_item_is_collected_once_a_day(session_factory, clock, shop, tool) -> None:
    for product_no in (1001, 1002, 1003):
        add_item(session_factory, product_no, attempted_at=day(-1))

    at(clock, day(0))
    assert tool.collect() == CollectionRun(collected=3)
    # 같은 날에는 몇 번을 확인해도 다시 요청하지 않는다.
    at(clock, day(0, 23, 59))
    assert tool.collect() == CollectionRun()
    assert sorted(requested(shop)) == [1001, 1002, 1003]

    at(clock, day(1))
    assert tool.collect() == CollectionRun(collected=3)
    assert len(shop.requests) == 6


def test_automatic_requests_keep_ten_seconds_apart(session_factory, clock, shop, tool) -> None:
    for product_no in (1001, 1002, 1003):
        add_item(session_factory, product_no, attempted_at=day(-1))
    shop.duration = 2.0

    at(clock, day(0))
    tool.collect()

    starts = shop.request_times
    # 간격은 앞 요청이 끝난 때부터 잰다. 응답에 2초가 걸리므로 시작 사이는 12초다.
    assert [(b - a).total_seconds() for a, b in zip(starts, starts[1:], strict=False)] == [12, 12]
    assert shop.max_in_flight == 1


def test_items_never_collected_come_first(session_factory, clock, shop, tool) -> None:
    add_item(session_factory, 1001, attempted_at=day(-1))
    add_item(session_factory, 1002, attempted_at=day(-3))
    add_item(session_factory, 1003, attempted_at=None)

    at(clock, day(0))
    tool.collect()

    assert requested(shop) == [1003, 1002, 1001]


def test_registration_counts_as_that_days_collection(session_factory, clock, shop, tool) -> None:
    at(clock, day(0, 10))
    state = asyncio.run(tool.catalog.register(URL.format(1001)))

    assert tool.collect() == CollectionRun()
    assert requested(shop) == [1001]

    at(clock, day(1))
    assert tool.collect() == CollectionRun(collected=1)
    assert len(prices(session_factory, state.item.id)) == 2


def test_untracked_items_are_not_collected(session_factory, clock, shop, tool) -> None:
    add_item(session_factory, 1001, tracking=False, attempted_at=day(-1))

    at(clock, day(0))

    assert tool.collect() == CollectionRun()
    assert shop.requests == []


def test_tracking_turned_back_on_is_collected_at_the_next_check(
    session_factory, clock, shop, tool
) -> None:
    item_id = add_item(session_factory, 1001, tracking=False, attempted_at=day(-5))
    at(clock, day(0, 15))
    assert tool.collect() == CollectionRun()

    tool.catalog.update(item_id, tracking=True)

    assert tool.collect() == CollectionRun(collected=1)
    # 껐다 켜기를 되풀이해도 그날은 한 번뿐이다.
    tool.catalog.update(item_id, tracking=False)
    tool.catalog.update(item_id, tracking=True)
    assert tool.collect() == CollectionRun()
    assert requested(shop) == [1001]


def test_the_pc_local_date_decides_the_day(session_factory, clock, shop) -> None:
    tool = Tool(session_factory, clock, shop, tz=KST)
    # 한국 시각 11월 30일 05:00에 수집한 상품.
    add_item(session_factory, 1001, attempted_at=datetime(2026, 11, 29, 20, 0, tzinfo=UTC))

    # 같은 날 23:30(한국 시각). UTC로는 날짜가 다르지만 다시 수집하지 않는다.
    at(clock, datetime(2026, 11, 30, 14, 30, tzinfo=UTC))
    assert tool.collect() == CollectionRun()
    # 12월 1일 03:59(한국 시각)는 아직 수집 시각 전이다.
    at(clock, datetime(2026, 11, 30, 18, 59, tzinfo=UTC))
    assert tool.collect() == CollectionRun()

    at(clock, datetime(2026, 11, 30, 19, 0, tzinfo=UTC))
    assert tool.collect() == CollectionRun(collected=1)


# --- 기록 ---


def test_prices_are_recorded_seven_days_in_a_row(session_factory, clock, shop, tool) -> None:
    """단계 2의 완료 기준: 등록한 상품의 가격이 7일 연속 기록된다."""
    at(clock, day(0, 10))
    shop.responses.append(httpx.Response(200, text=product_page(1001, price=178_000)))
    item_id = asyncio.run(tool.catalog.register(URL.format(1001))).item.id

    daily = [178_000, 178_000, 168_000, 168_000, 178_000, 189_000, 189_000]
    for n, price in enumerate(daily, start=1):
        at(clock, day(n))
        shop.responses.append(httpx.Response(200, text=product_page(1001, price=price)))
        assert tool.collect() == CollectionRun(collected=1)

    detail = tool.catalog.get(item_id)
    assert [snapshot.price for snapshot in detail.history] == [178_000, *daily]
    assert [snapshot.fetched_at.date() for snapshot in detail.history] == [
        (DAY + timedelta(days=n)).date() for n in range(8)
    ]
    assert detail.state.price == 189_000
    assert detail.state.first_price == 178_000
    assert detail.state.lowest_price == 168_000
    assert detail.state.change == 11_000
    assert detail.state.data_status == DataStatus.OK
    assert stored(session_factory, item_id).last_fetch_success_at == day(7)


def test_sold_out_is_recorded_with_the_price(session_factory, clock, shop, tool) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    shop.responses.append(
        httpx.Response(
            200,
            text=product_page(1001, price=79_800, availability="https://schema.org/OutOfStock"),
        )
    )

    at(clock, day(0))
    tool.collect()

    state = tool.catalog.get(item_id).state
    assert (state.price, state.sold_out) == (79_800, True)


def test_days_the_pc_was_off_are_left_empty(session_factory, clock, shop, tool) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    at(clock, day(0))
    tool.collect()

    # 사흘 꺼져 있다가 나흘째 오후에 켰다. 빈 날을 채우지 않고 한 번만 수집한다.
    at(clock, day(4, 15))
    assert tool.collect() == CollectionRun(collected=1)

    history = tool.catalog.get(item_id).history
    assert [snapshot.fetched_at for snapshot in history] == [day(0), day(4, 15)]
    assert len(shop.requests) == 2


def test_names_changed_by_the_user_are_kept(session_factory, clock, shop, tool) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    tool.catalog.update(item_id, name="내가 붙인 이름")
    shop.responses.append(httpx.Response(200, text=product_page(1001, name="샵이 바꾼 이름")))

    at(clock, day(0))
    tool.collect()

    assert stored(session_factory, item_id).name == "내가 붙인 이름"


def test_week_ago_price_follows_the_daily_records(session_factory, clock, shop, tool) -> None:
    """등록한 지 7일이 될 때까지는 첫 값, 그 뒤로는 7일 전까지의 마지막 기록과 견준다."""
    at(clock, day(0, 10))
    answer(shop, 1001, 178_000)
    item_id = asyncio.run(tool.catalog.register(URL.format(1001))).item.id

    daily = [177_000, 176_000, 175_000, 174_000, 173_000, 172_000, 171_000, 170_000, 169_000]
    seen = []
    for n, price in enumerate(daily, start=1):
        at(clock, day(n))
        answer(shop, 1001, price)
        assert tool.collect() == CollectionRun(collected=1)
        # 그날 낮 12시에 화면을 열었다.
        at(clock, day(n, 12))
        state = tool.catalog.get(item_id).state
        assert (state.price, state.first_price) == (price, 178_000)
        seen.append(state.week_ago_price)

    # 7일째 낮의 7일 전은 등록한 날 낮이고, 그때까지의 기록은 등록할 때의 값뿐이다.
    # 8일째부터는 첫날, 둘째 날 새벽에 수집한 값이다.
    assert seen == [178_000] * 7 + [177_000, 176_000]


# --- 수집 실패 ---


def test_a_failure_is_counted_and_not_retried_that_day(session_factory, clock, shop) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    tool = Tool(session_factory, clock, shop)
    shop.responses.append(httpx.Response(500))

    at(clock, day(0))
    assert tool.collect() == CollectionRun(failed=1)
    assert stored(session_factory, item_id).consecutive_failures == 1
    assert prices(session_factory, item_id) == []

    # 프로그램을 다시 켜도 오늘은 다시 요청하지 않는다.
    at(clock, day(0, 9))
    restarted = Tool(session_factory, clock, shop)
    assert restarted.collect() == CollectionRun()
    assert len(shop.requests) == 1


def test_other_items_are_still_collected_after_a_failure(session_factory, clock, shop, tool):
    failing = add_item(session_factory, 1001, attempted_at=day(-2))
    working = add_item(session_factory, 1002, attempted_at=day(-1))
    shop.responses.append(httpx.Response(200, text="<html>가격이 없는 페이지</html>"))

    at(clock, day(0))

    assert tool.collect() == CollectionRun(collected=1, failed=1)
    assert stored(session_factory, failing).consecutive_failures == 1
    assert len(prices(session_factory, working)) == 1


def test_three_failures_in_a_row_mark_the_item_failed(session_factory, clock, shop, tool) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))

    for n in range(3):
        at(clock, day(n))
        shop.responses.append(httpx.Response(404))
        assert tool.collect() == CollectionRun(failed=1)
        expected = DataStatus.FAILED if n == 2 else DataStatus.OK if n == 0 else DataStatus.STALE
        assert tool.status_of(item_id) == expected

    # 실패 상태에서도 하루에 한 번은 계속 시도하고, 성공하면 정상으로 돌아온다.
    at(clock, day(3))
    assert tool.collect() == CollectionRun(collected=1)
    assert stored(session_factory, item_id).consecutive_failures == 0
    assert tool.status_of(item_id) == DataStatus.OK


def test_item_becomes_stale_after_thirty_six_hours(session_factory, clock, shop, tool) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(0))

    at(clock, day(1, 16))
    assert tool.status_of(item_id) == DataStatus.OK
    at(clock, day(1, 16, 1))
    assert tool.status_of(item_id) == DataStatus.STALE


# --- 요청 도중에 꺼지거나 날짜가 바뀔 때 ---


def test_a_request_cut_off_midway_is_not_sent_again_that_day(session_factory, clock, shop) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    tool = Tool(session_factory, clock, shop)
    at(clock, day(0, 9))

    async def turn_off_while_waiting_for_the_shop() -> None:
        shop.gate = asyncio.Event()
        collecting = asyncio.create_task(tool.collection.collect_due())
        while not shop.requests:
            await asyncio.sleep(0)
        collecting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await collecting

    asyncio.run(turn_off_while_waiting_for_the_shop())
    shop.gate = None

    # 10분 뒤에 다시 켰다. 오늘 이미 요청을 보낸 상품이므로 다시 보내지 않는다.
    at(clock, day(0, 9, 10))
    restarted = Tool(session_factory, clock, shop)
    assert restarted.collect() == CollectionRun()
    assert requested(shop) == [1001]
    assert stored(session_factory, item_id).consecutive_failures == 0

    at(clock, day(1))
    assert restarted.collect() == CollectionRun(collected=1)


def test_a_run_that_crosses_midnight_stops_until_four(session_factory, clock, shop, tool) -> None:
    for product_no in (1001, 1002, 1003):
        add_item(session_factory, product_no, attempted_at=day(-1))

    # 23:59:55에 켰다. 첫 요청 뒤 10초를 기다리면 날짜가 바뀌어 수집 시각 전이 된다.
    at(clock, day(0, 23, 59) + timedelta(seconds=55))
    assert tool.collect() == CollectionRun(collected=1)
    assert requested(shop) == [1001]
    assert shop.request_times == [day(0, 23, 59) + timedelta(seconds=55)]

    # 새 날의 수집은 4시에 세 상품 모두 한다.
    at(clock, day(1))
    assert tool.collect() == CollectionRun(collected=3)


def test_an_attempt_time_from_a_clock_that_ran_ahead_does_not_block(
    session_factory, clock, shop, tool
) -> None:
    """PC 시계가 한 달 앞서 있을 때 수집했다가 시계를 바로잡은 경우."""
    add_item(session_factory, 1001, attempted_at=day(30))

    at(clock, day(0))

    assert tool.collect() == CollectionRun(collected=1)
    assert tool.collect() == CollectionRun()


# --- 네트워크가 끊겼을 때 ---


def test_an_unreachable_shop_pauses_the_run_without_counting_failures(
    session_factory, clock, shop, tool
) -> None:
    ids = [add_item(session_factory, no, attempted_at=day(-1)) for no in (1001, 1002, 1003)]
    at(clock, day(0))
    # 연결하지 못하면 한 번 더 시도한다. 두 번 다 실패했다.
    shop.responses += [httpx.ConnectError("연결 실패"), httpx.ConnectTimeout("시간 초과")]

    assert tool.collect() == CollectionRun(stopped=True)

    # 샵에 닿지 않았으므로 상품의 실패도 오늘의 시도도 아니다. 남은 상품에도 보내지 않는다.
    assert requested(shop) == [1001, 1001]
    for item_id in ids:
        item = stored(session_factory, item_id)
        assert (item.consecutive_failures, item.last_fetch_attempt_at) == (0, day(-1))
    # 한 시간 동안은 다시 시도하지 않는다. 끊긴 채로 하루 상한을 다 쓰지 않는다.
    at(clock, day(0, 4, 59))
    assert tool.collect() == CollectionRun(stopped=True)
    assert len(shop.requests) == 2

    # 한 시간 뒤, 네트워크가 돌아와 있으면 세 상품 모두 수집한다.
    at(clock, day(0, 5, 1))
    assert tool.collect() == CollectionRun(collected=3)
    assert tool.fetcher.requests_today() == 5


def test_a_request_that_reached_the_shop_once_is_not_sent_again_that_day(
    session_factory, clock, shop, tool
) -> None:
    """첫 시도는 샵에 닿았고 다시 시도만 연결하지 못했다. 그 상품은 오늘 시도한 것이다."""
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    add_item(session_factory, 1002, attempted_at=day(-1))
    at(clock, day(0, 9))
    shop.responses += [httpx.ReadError("끊김"), httpx.ConnectError("연결 실패")]

    assert tool.collect() == CollectionRun(collected=1, failed=1)

    assert requested(shop) == [1001, 1001, 1002]
    assert stored(session_factory, item_id).consecutive_failures == 1
    at(clock, day(0, 11))
    assert tool.collect() == CollectionRun()
    assert len(shop.requests) == 3


def test_a_retry_does_not_slip_into_the_next_day(session_factory, clock, shop, tool) -> None:
    """자정 직전에 연결하지 못했다. 다시 시도는 날짜가 바뀐 뒤라 보내지 않는다."""
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    at(clock, day(0, 23, 59) + timedelta(seconds=55))
    shop.responses.append(httpx.ConnectError("연결 실패"))

    run = tool.collect()

    assert run == CollectionRun(stopped=True)
    assert run.cause == "unreachable"
    assert shop.request_times == [day(0, 23, 59) + timedelta(seconds=55)]
    assert stored(session_factory, item_id).last_fetch_attempt_at == day(-1)
    # 새 날에는 4시 이후에 한 번만 요청한다.
    at(clock, day(1, 4, 0))
    assert tool.collect() == CollectionRun(collected=1)
    assert len(shop.requests) == 2
    assert len(prices(session_factory, item_id)) == 1


def test_a_fetcher_that_never_announces_sending_still_gets_one_request_a_day(
    session_factory, clock
) -> None:
    """보내기 전에 알려 주지 않는 수집기를 끼워도 하루 한 번은 지켜진다."""
    first = add_item(session_factory, 1001, attempted_at=day(-1))
    second = add_item(session_factory, 1002, attempted_at=day(-1))

    class Silent:
        def __init__(self) -> None:
            self.calls: list[int] = []

        async def fetch_product(
            self, product_no: int, *, by_user: bool = False, before_send=None
        ) -> ProductInfo:
            self.calls.append(product_no)
            if product_no == 1002:
                raise FetchFailed("실패")
            return ProductInfo(
                product_no=product_no, name="상품", image_url=None, price=1000, sold_out=False
            )

        def requests_today(self) -> int:
            return 0

        def paused_today(self) -> bool:
            return False

        def halted(self) -> bool:
            return False

    fetcher = Silent()
    collection = PriceCollection(session_factory, fetcher, now=clock.now, local_tz=UTC)
    at(clock, day(0))

    assert asyncio.run(collection.collect_due()) == CollectionRun(collected=1, failed=1)
    assert asyncio.run(collection.collect_due()) == CollectionRun()
    assert fetcher.calls == [1001, 1002]
    assert stored(session_factory, first).last_fetch_attempt_at == day(0)
    assert stored(session_factory, second).last_fetch_attempt_at == day(0)


def test_a_connection_dropped_midway_counts_as_a_failure(session_factory, clock, shop, tool):
    """연결은 됐는데 응답을 받다가 끊긴 요청은 샵에 닿은 것이다. 그 상품의 실패로 센다."""
    failing = add_item(session_factory, 1001, attempted_at=day(-2))
    add_item(session_factory, 1002, attempted_at=day(-1))
    at(clock, day(0))
    shop.responses += [httpx.ReadError("끊김"), httpx.ReadError("끊김")]

    assert tool.collect() == CollectionRun(collected=1, failed=1)
    assert stored(session_factory, failing).consecutive_failures == 1
    assert tool.collect() == CollectionRun()


# --- 샵이 거절했을 때 ---


def test_a_refusal_stops_the_run(session_factory, clock, shop, tool) -> None:
    first = add_item(session_factory, 1001, attempted_at=day(-3))
    second = add_item(session_factory, 1002, attempted_at=day(-2))
    add_item(session_factory, 1003, attempted_at=day(-1))
    shop.responses.append(httpx.Response(200, text=product_page(1001)))
    refuse(shop)

    at(clock, day(0))
    run = tool.collect()
    assert run == CollectionRun(collected=1, stopped=True)
    assert run.cause == "refused"

    # 거절은 상품의 실패가 아니다. 남은 상품에는 요청하지 않는다.
    assert requested(shop) == [1001, 1002]
    assert len(prices(session_factory, first)) == 1
    assert stored(session_factory, second).consecutive_failures == 0
    # 그날은 더 요청하지 않는다.
    at(clock, day(0, 20))
    assert tool.collect() == CollectionRun(stopped=True)
    assert len(shop.requests) == 2


def test_the_next_day_tries_once_after_a_refusal(session_factory, clock, shop, tool) -> None:
    for product_no in (1001, 1002, 1003):
        add_item(session_factory, product_no, attempted_at=day(-1))

    for n in range(2):
        at(clock, day(n))
        refuse(shop, 403)
        assert tool.collect() == CollectionRun(stopped=True)
        assert len(shop.requests) == n + 1
    assert tool.fetcher.halted() is False


def test_three_refused_days_halt_until_the_user_resumes(session_factory, clock, shop, tool):
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    for n in range(3):
        at(clock, day(n))
        refuse(shop, (403, 429, 503)[n])
        tool.collect()

    assert tool.fetcher.halted() is True
    assert tool.status_of(item_id) == DataStatus.HALTED

    # 중지된 동안에는 날이 바뀌어도 수집, 등록, 검색 모두 샵에 요청하지 않는다.
    at(clock, day(5, 10))
    assert tool.collect() == CollectionRun(stopped=True)
    with pytest.raises(CollectionHalted):
        asyncio.run(tool.catalog.register(URL.format(2002)))
    with pytest.raises(CollectionHalted):
        asyncio.run(tool.catalog.search("넨도로이드"))
    assert len(shop.requests) == 3

    # 프로그램을 다시 켜도 중지는 이어진다.
    assert Tool(session_factory, clock, shop).fetcher.halted() is True

    tool.fetcher.resume()
    assert tool.fetcher.halted() is False
    assert tool.collect() == CollectionRun(collected=1)
    assert tool.status_of(item_id) == DataStatus.OK


def test_resuming_on_a_refused_day_waits_until_tomorrow(session_factory, clock, shop, tool):
    add_item(session_factory, 1001, attempted_at=day(-1))
    for n in range(3):
        at(clock, day(n))
        refuse(shop)
        tool.collect()

    tool.fetcher.resume()

    assert tool.fetcher.halted() is False
    assert tool.fetcher.paused_today() is True
    tool.collect()
    with pytest.raises(ShopRefused):
        asyncio.run(tool.catalog.register(URL.format(2002)))
    assert len(shop.requests) == 3
    # 다음 날에는 다시 요청한다. 풀고 난 뒤의 거절은 처음부터 다시 센다.
    at(clock, day(3))
    refuse(shop)
    tool.collect()
    assert len(shop.requests) == 4
    assert tool.fetcher.halted() is False
    # 프로그램을 다시 켜도 풀린 상태가 이어진다.
    assert Tool(session_factory, clock, shop).fetcher.halted() is False


def test_days_without_requests_do_not_break_the_streak(session_factory, clock, shop, tool) -> None:
    add_item(session_factory, 1001, attempted_at=day(-1))

    # PC를 하루 걸러, 그다음에는 사흘 뒤에 켰다. 요청을 보낸 날로는 사흘 연속이다.
    for n in (0, 2, 5):
        assert tool.fetcher.halted() is False
        at(clock, day(n))
        refuse(shop)
        tool.collect()

    assert tool.fetcher.halted() is True


def test_days_without_any_response_do_not_break_the_streak(
    session_factory, clock, shop, tool
) -> None:
    add_item(session_factory, 1001, attempted_at=day(-1))
    for n in range(2):
        at(clock, day(n))
        refuse(shop)
        tool.collect()

    # 사흘째에는 네트워크가 끊겨 샵의 응답을 한 번도 받지 못했다. 꺼져 있던 날과 같이 건너뛴다.
    at(clock, day(2))
    shop.responses += [httpx.ConnectError("연결 실패")] * 2
    tool.collect()
    assert tool.fetcher.halted() is False

    at(clock, day(3))
    refuse(shop)
    tool.collect()
    assert tool.fetcher.halted() is True


def test_resuming_when_not_halted_keeps_the_count(session_factory, clock, shop, tool) -> None:
    add_item(session_factory, 1001, attempted_at=day(-1))
    for n in range(2):
        at(clock, day(n))
        refuse(shop)
        tool.collect()

    tool.fetcher.resume()  # 중지 상태가 아닐 때 눌러도 지금까지 센 것은 그대로다.

    at(clock, day(2))
    refuse(shop)
    tool.collect()
    assert tool.fetcher.halted() is True


def test_a_day_without_refusal_breaks_the_streak(session_factory, clock, shop, tool) -> None:
    add_item(session_factory, 1001, attempted_at=day(-1))

    for n, refused in enumerate([True, True, False, True, True]):
        at(clock, day(n))
        if refused:
            refuse(shop)
        tool.collect()
        assert tool.fetcher.halted() is False

    at(clock, day(5))
    refuse(shop)
    tool.collect()
    assert tool.fetcher.halted() is True


def test_a_refused_registration_counts_as_a_refused_day(session_factory, clock, shop, tool):
    """수집만이 아니라 사용자가 누른 요청이 받은 거절도 같은 날로 센다."""
    add_item(session_factory, 1001, attempted_at=day(-1))
    for n in range(2):
        at(clock, day(n))
        refuse(shop)
        tool.collect()

    at(clock, day(2, 1))  # 수집 시각 전에 등록을 눌렀다.
    assert tool.fetcher.halted() is False
    refuse(shop)
    with pytest.raises(ShopRefused):
        asyncio.run(tool.catalog.register(URL.format(2002)))

    assert len(shop.requests) == 3
    assert tool.fetcher.halted() is True


def test_the_daily_limit_stops_the_run(session_factory, clock, shop, tool) -> None:
    for product_no in (1001, 1002, 1003):
        add_item(session_factory, product_no, attempted_at=day(-1))
    at(clock, day(0))
    with session_factory() as session:
        session.add_all(FetchLog(requested_at=day(0, 1), status_code=200) for _ in range(99))
        session.commit()

    run = tool.collect()
    assert run == CollectionRun(collected=1, stopped=True)
    assert run.cause == "limit"
    assert len(shop.requests) == 1
    # 상한에 걸린 상품은 실패로 세지 않고 수집할 상품으로 남는다.
    with session_factory() as session:
        assert session.scalars(select(Item.consecutive_failures)).all() == [0, 0, 0]
    assert len(tool.collection.due_items()) == 2
    assert tool.collect() == CollectionRun(stopped=True)
    assert len(shop.requests) == 1
    at(clock, day(1))
    assert tool.collect() == CollectionRun(collected=3)


def test_item_untracked_while_waiting_is_skipped(session_factory, clock) -> None:
    first = add_item(session_factory, 1001, attempted_at=day(-2))
    second = add_item(session_factory, 1002, attempted_at=day(-1))

    class TurnsOffTheNext:
        """첫 상품을 가져오는 동안 사용자가 다음 상품의 추적을 끈다."""

        def __init__(self) -> None:
            self.calls: list[int] = []

        async def fetch_product(
            self, product_no: int, *, by_user: bool = False, before_send=None
        ) -> ProductInfo:
            # 실제 수집기처럼 보내기 바로 전에 알린다. 여기서 오류가 나면 보내지 않는다.
            before_send()
            self.calls.append(product_no)
            assert by_user is False
            with session_factory() as session:
                session.get(Item, second).tracking = False
                session.commit()
            return ProductInfo(
                product_no=product_no, name="상품", image_url=None, price=1000, sold_out=False
            )

        def requests_today(self) -> int:
            return 0

        def paused_today(self) -> bool:
            return False

        def halted(self) -> bool:
            return False

    fetcher = TurnsOffTheNext()
    collection = PriceCollection(session_factory, fetcher, now=clock.now, local_tz=UTC)
    at(clock, day(0))

    assert asyncio.run(collection.collect_due()) == CollectionRun(collected=1)
    assert fetcher.calls == [1001]
    assert prices(session_factory, first) == [1000]


# --- 요청 도중에 상품이 지워졌을 때 ---


def collect_while(tool: Tool, shop: Shop, meanwhile: Callable[[], object]) -> tuple:
    """수집을 시작하고, 샵이 첫 요청의 응답을 쥐고 있는 사이에 `meanwhile`을 한다.

    수집 결과와 `meanwhile`이 돌려준 값을 함께 돌려준다.
    """

    async def run() -> tuple:
        shop.gate = asyncio.Event()
        collecting = asyncio.create_task(tool.collection.collect_due())
        while not shop.requests:
            await asyncio.sleep(0)
        result = meanwhile()
        shop.gate.set()
        return await collecting, result

    try:
        return asyncio.run(run())
    finally:
        shop.gate = None


@pytest.mark.parametrize("path", ["success", "failure", "unreachable"])
def test_an_answer_is_not_recorded_on_another_item_that_took_the_id(
    session_factory, clock, shop, tool, path: str
) -> None:
    """응답을 기다리는 사이에 상품을 지우고 다른 상품을 등록했다. SQLite는 지운 id를 다시 준다."""
    old_id = add_item(session_factory, 1001, attempted_at=day(-1))
    add_snapshot(session_factory, old_id, 999_000)
    shop.responses += {
        "success": [],
        "failure": [httpx.Response(500)],
        # 연결하지 못하면 한 번 더 시도한다. 두 번 다 실패했다.
        "unreachable": [httpx.ConnectError("연결 실패"), httpx.ConnectError("연결 실패")],
    }[path]
    at(clock, day(0))

    def replace() -> int:
        tool.catalog.delete(old_id)
        # 방금 등록한 상품처럼, 등록할 때의 가격 기록 하나와 오늘 시도한 시각이 있다.
        new_id = add_item(session_factory, 2002, attempted_at=clock.now())
        add_snapshot(session_factory, new_id, 500_000, fetched_at=clock.now())
        return new_id

    run, new_id = collect_while(tool, shop, replace)

    assert new_id == old_id
    assert set(requested(shop)) == {1001}
    # 새 상품에는 가격 기록도, 실패 횟수도, 시도한 시각도 남지 않는다.
    new = stored(session_factory, new_id)
    assert new.product_no == 2002
    assert prices(session_factory, new_id) == [500_000]
    assert new.consecutive_failures == 0
    assert (new.last_fetch_attempt_at, new.last_fetch_success_at) == (day(0), day(0))
    # 앞 상품의 가격(999,000원)과 견준 변화를 새 상품의 것으로 알리지도 않는다.
    assert run.events == ()
    # 버린 응답은 수집한 것으로도 실패한 것으로도 세지 않는다.
    assert (run.collected, run.failed) == (0, 0)
    if path == "unreachable":
        assert (run.stopped, run.cause) == (True, "unreachable")


def test_an_item_deleted_while_the_shop_answers_leaves_no_record(
    session_factory, clock, shop, tool
) -> None:
    doomed = add_item(session_factory, 1001, attempted_at=day(-2))
    kept = add_item(session_factory, 1002, attempted_at=day(-1))
    at(clock, day(0))

    run, _ = collect_while(tool, shop, lambda: tool.catalog.delete(doomed))

    # 응답은 버리고, 남은 상품의 수집은 이어 간다.
    assert requested(shop) == [1001, 1002]
    assert run == CollectionRun(collected=1)
    assert stored(session_factory, doomed) is None
    with session_factory() as session:
        assert session.scalars(select(PriceSnapshot.item_id)).all() == [kept]


def test_an_item_replaced_before_its_turn_is_not_requested(
    session_factory, clock, shop, tool
) -> None:
    """차례를 기다리는 사이에 지워지고 다른 상품이 그 id를 받았다."""
    add_item(session_factory, 1001, attempted_at=day(-2))
    second = add_item(session_factory, 1002, attempted_at=day(-1))
    at(clock, day(0))

    def replace() -> int:
        tool.catalog.delete(second)
        return add_item(session_factory, 2002, attempted_at=None)

    run, new_id = collect_while(tool, shop, replace)

    assert new_id == second
    # 지운 상품의 번호로는 요청하지 않고, 그 요청을 새 상품이 시도한 것으로 남기지도 않는다.
    assert run == CollectionRun(collected=1)
    assert requested(shop) == [1001]
    assert stored(session_factory, new_id).last_fetch_attempt_at is None
    assert prices(session_factory, new_id) == []
    # 새 상품은 다음 확인 때 제 번호로 수집한다.
    assert tool.collect() == CollectionRun(collected=1)
    assert requested(shop) == [1001, 2002]
    assert len(prices(session_factory, new_id)) == 1


# --- 알릴 만한 변화 (기획서 F-07) ---


@pytest.mark.parametrize(
    ("before", "after", "dropped_by", "restocked"),
    [
        pytest.param((100_000, False), (90_000, False), 10_000, False, id="price-drop"),
        pytest.param((100_000, True), (100_000, False), 0, True, id="restock"),
        pytest.param((100_000, True), (90_000, False), 10_000, True, id="drop-and-restock"),
        # 값은 올랐지만 품절이 풀렸다.
        pytest.param((100_000, True), (120_000, False), 0, True, id="restock-at-a-higher-price"),
    ],
)
@pytest.mark.parametrize("status", [ItemStatus.WISHLIST, ItemStatus.RESERVED])
def test_a_price_drop_or_a_restock_is_reported(
    session_factory, clock, shop, tool, status, before, after, dropped_by, restocked
) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1), status=status)
    add_snapshot(session_factory, item_id, before[0], sold_out=before[1])
    answer(shop, 1001, after[0], sold_out=after[1])

    at(clock, day(0))
    run = tool.collect()

    assert run == CollectionRun(collected=1)
    # 이름은 샵 페이지의 것이 아니라 도구에 저장된 것이다.
    assert run.events == (
        PriceEvent(
            item_id=item_id,
            name="상품 1001",
            price=after[0],
            dropped_by=dropped_by,
            restocked=restocked,
        ),
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param((100_000, False), (110_000, False), id="price-rise"),
        pytest.param((100_000, False), (100_000, True), id="sold-out"),
        pytest.param((100_000, False), (110_000, True), id="rise-and-sold-out"),
        pytest.param((100_000, False), (100_000, False), id="no-change"),
        pytest.param((100_000, True), (100_000, True), id="still-sold-out"),
        # 품절인 상품은 가격이 내렸어도 살 수 없으므로 알리지 않는다.
        pytest.param((100_000, True), (99_000, True), id="drop-while-sold-out"),
        pytest.param((100_000, False), (90_000, True), id="drop-and-sold-out"),
    ],
)
def test_other_changes_are_not_reported(session_factory, clock, shop, tool, before, after) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    add_snapshot(session_factory, item_id, before[0], sold_out=before[1])
    answer(shop, 1001, after[0], sold_out=after[1])

    at(clock, day(0))
    run = tool.collect()

    assert run == CollectionRun(collected=1)
    assert run.events == ()
    assert prices(session_factory, item_id) == [before[0], after[0]]


def test_changes_of_owned_items_are_not_reported(session_factory, clock, shop, tool) -> None:
    # 보유 상품도 추적을 다시 켜 두면 수집한다. 이미 산 것이라 알리지는 않는다.
    item_id = add_item(session_factory, 1001, attempted_at=day(-1), status=ItemStatus.OWNED)
    add_snapshot(session_factory, item_id, 100_000, sold_out=True)
    answer(shop, 1001, 90_000)

    at(clock, day(0))
    run = tool.collect()

    assert run == CollectionRun(collected=1)
    assert run.events == ()
    assert prices(session_factory, item_id) == [100_000, 90_000]


def test_the_first_record_of_an_item_is_not_reported(session_factory, clock, shop, tool) -> None:
    # 가격 기록이 아직 없는 상품. 견줄 앞 기록이 없다.
    item_id = add_item(session_factory, 1001, attempted_at=None)
    answer(shop, 1001, 90_000)

    at(clock, day(0))
    run = tool.collect()

    assert run == CollectionRun(collected=1)
    assert run.events == ()
    assert prices(session_factory, item_id) == [90_000]


def test_a_change_is_measured_from_the_record_just_before(
    session_factory, clock, shop, tool
) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(-1))
    add_snapshot(session_factory, item_id, 100_000, sold_out=True, fetched_at=day(-3))
    add_snapshot(session_factory, item_id, 80_000, fetched_at=day(-2))

    # 등록 때(100,000원, 품절)보다는 싸고 품절도 아니지만, 바로 앞 기록보다는 올랐다.
    at(clock, day(0))
    answer(shop, 1001, 90_000)
    assert tool.collect().events == ()

    # 다음 날 바로 앞 기록(90,000원)보다 5,000원 내렸다.
    at(clock, day(1))
    answer(shop, 1001, 85_000)
    assert tool.collect().events == (
        PriceEvent(
            item_id=item_id, name="상품 1001", price=85_000, dropped_by=5_000, restocked=False
        ),
    )

    # 그대로인 날에는 어제의 내림을 다시 알리지 않는다.
    at(clock, day(2))
    answer(shop, 1001, 85_000)
    assert tool.collect().events == ()


def test_a_run_reports_every_change_in_the_order_collected(
    session_factory, clock, shop, tool
) -> None:
    dropped = add_item(session_factory, 1001, attempted_at=day(-4))
    risen = add_item(session_factory, 1002, attempted_at=day(-3))
    failing = add_item(session_factory, 1003, attempted_at=day(-2))
    restocked = add_item(session_factory, 1004, attempted_at=day(-1))
    tool.catalog.update(restocked, name="내가 붙인 이름")
    for item_id in (dropped, risen, failing):
        add_snapshot(session_factory, item_id, 100_000)
    add_snapshot(session_factory, restocked, 100_000, sold_out=True)
    answer(shop, 1001, 70_000)
    answer(shop, 1002, 130_000)
    shop.responses.append(httpx.Response(500))
    answer(shop, 1004, 100_000)

    at(clock, day(0))
    run = tool.collect()

    assert run == CollectionRun(collected=3, failed=1)
    assert run.events == (
        PriceEvent(
            item_id=dropped, name="상품 1001", price=70_000, dropped_by=30_000, restocked=False
        ),
        PriceEvent(
            item_id=restocked, name="내가 붙인 이름", price=100_000, dropped_by=0, restocked=True
        ),
    )


@pytest.mark.parametrize("cause", ["refused", "unreachable", "limit"])
def test_a_stopped_run_still_reports_what_it_saw(
    session_factory, clock, shop, tool, cause: str
) -> None:
    first = add_item(session_factory, 1001, attempted_at=day(-2))
    second = add_item(session_factory, 1002, attempted_at=day(-1))
    for item_id in (first, second):
        add_snapshot(session_factory, item_id, 100_000)
    at(clock, day(0))
    answer(shop, 1001, 90_000)
    if cause == "refused":
        refuse(shop)
    elif cause == "unreachable":
        shop.responses += [httpx.ConnectError("연결 실패"), httpx.ConnectError("연결 실패")]
    else:
        with session_factory() as session:
            session.add_all(FetchLog(requested_at=day(0, 1), status_code=200) for _ in range(99))
            session.commit()

    run = tool.collect()

    assert run == CollectionRun(collected=1, stopped=True)
    assert run.cause == cause
    # 멈추기 전에 수집한 상품의 변화는 담겨 있다.
    assert run.events == (
        PriceEvent(
            item_id=first, name="상품 1001", price=90_000, dropped_by=10_000, restocked=False
        ),
    )


def test_a_run_with_nothing_to_collect_reports_nothing(session_factory, clock, shop, tool) -> None:
    item_id = add_item(session_factory, 1001, attempted_at=day(0, 4))
    add_snapshot(session_factory, item_id, 100_000)

    at(clock, day(0, 9))

    assert tool.collect().events == ()
    assert shop.requests == []
