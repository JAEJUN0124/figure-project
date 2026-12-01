"""수집기가 요청 간격, 하루 상한, 거절 응답 뒤의 중지를 강제하는지 확인한다.

샵 응답은 가짜 전송 계층이 대신하고, 시계와 대기 함수는 FakeClock으로 바꿔 끼운다.
"""

from __future__ import annotations

import asyncio
import gzip
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from figurevault.errors import (
    DailyLimitReached,
    FetchFailed,
    InvalidValue,
    ParseFailed,
    ProductNotFound,
    ShopRefused,
)
from figurevault.models.fetch_log import FetchLog
from figurevault.services.fetcher import USER_AGENT, Fetcher
from tests.conftest import FakeClock
from tests.pages import product_page, search_page


class Shop:
    """가짜 샵. 받은 요청을 기록하고 정해 둔 응답을 돌려준다."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.requests: list[httpx.Request] = []
        self.request_times: list[datetime] = []
        self.responses: list[httpx.Response | Exception] = []
        self.in_flight = 0
        self.max_in_flight = 0
        # 응답하는 데 걸리는 시간(초).
        self.duration = 0.0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.request_times.append(self.clock.now())
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        await asyncio.sleep(0)
        self.clock.advance(seconds=self.duration)
        self.in_flight -= 1
        if self.responses:
            planned = self.responses.pop(0)
            if isinstance(planned, Exception):
                raise planned
            return planned
        if request.url.path == "/product/search.html":
            return httpx.Response(200, text=search_page())
        product_no = int(request.url.params["product_no"])
        return httpx.Response(200, text=product_page(product_no))


@pytest.fixture
def shop(clock: FakeClock) -> Shop:
    return Shop(clock)


def make_fetcher(session_factory, clock: FakeClock, shop: Shop, tz=UTC) -> Fetcher:
    return Fetcher(
        session_factory,
        transport=httpx.MockTransport(shop.handle),
        now=clock.now,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
        local_tz=tz,
    )


def logged(session_factory) -> list[int | None]:
    with session_factory() as session:
        return list(session.scalars(select(FetchLog.status_code).order_by(FetchLog.id)))


def add_logs(session_factory, when: datetime, count: int, status: int | None = 200) -> None:
    with session_factory() as session:
        session.add_all(FetchLog(requested_at=when, status_code=status) for _ in range(count))
        session.commit()


# --- 요청 내용 ---


def test_requests_fixed_url_and_identifies_itself(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    info = asyncio.run(fetcher.fetch_product(1001))

    assert info.product_no == 1001
    request = shop.requests[0]
    assert str(request.url) == "https://maniahouse.co.kr/product/detail.html?product_no=1001"
    assert request.method == "GET"
    assert request.headers["user-agent"] == USER_AGENT
    assert USER_AGENT.startswith("FigureVault/")
    assert "Mozilla" not in USER_AGENT
    assert logged(session_factory) == [200]


def test_cookies_are_not_kept_between_requests(session_factory, clock, shop) -> None:
    shop.responses.append(
        httpx.Response(200, text=product_page(1001), headers={"Set-Cookie": "sid=abc; Path=/"})
    )
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.fetch_product(1001)
        await fetcher.fetch_product(1002)

    asyncio.run(run())

    assert "cookie" not in shop.requests[1].headers


# --- 요청 간격 ---


def test_first_request_does_not_wait(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    asyncio.run(fetcher.fetch_product(1001))

    assert clock.sleeps == []


def test_second_request_waits_ten_seconds(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.fetch_product(1001)
        await fetcher.fetch_product(1002)

    asyncio.run(run())

    assert clock.sleeps == [10]
    assert shop.request_times[1] - shop.request_times[0] == timedelta(seconds=10)


def test_waits_only_for_the_remaining_time(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.fetch_product(1001)
        clock.advance(seconds=4)
        await fetcher.fetch_product(1002)
        clock.advance(seconds=30)
        await fetcher.fetch_product(1003)

    asyncio.run(run())

    assert clock.sleeps == [6]


def test_interval_continues_after_restart(session_factory, clock, shop) -> None:
    asyncio.run(make_fetcher(session_factory, clock, shop).fetch_product(1001))
    clock.advance(seconds=3)

    restarted = make_fetcher(session_factory, clock, shop)
    asyncio.run(restarted.fetch_product(1002))

    assert clock.sleeps == [7]


@pytest.mark.parametrize("hours", [-1, 1])
def test_changing_the_pc_clock_does_not_change_the_wait(
    session_factory, clock, shop, hours
) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.fetch_product(1001)
        clock.set_pc_clock(hours=hours)
        await fetcher.fetch_product(1002)

    asyncio.run(run())

    assert clock.sleeps == [10]


def test_restart_with_pc_clock_set_back_waits_one_interval(session_factory, clock, shop) -> None:
    asyncio.run(make_fetcher(session_factory, clock, shop).fetch_product(1001))
    clock.set_pc_clock(hours=-3)

    restarted = make_fetcher(session_factory, clock, shop)
    asyncio.run(restarted.fetch_product(1002))

    assert clock.sleeps == [10]


def test_interval_is_measured_from_the_end_of_the_previous_request(
    session_factory, clock, shop
) -> None:
    shop.duration = 4
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.fetch_product(1001)
        await fetcher.fetch_product(1002)

    asyncio.run(run())

    assert clock.sleeps == [10]
    assert shop.request_times[1] - shop.request_times[0] == timedelta(seconds=14)


def test_timed_out_request_is_retried_only_after_the_interval(
    session_factory, clock, shop, monkeypatch
) -> None:
    monkeypatch.setattr("figurevault.services.fetcher.REQUEST_TIMEOUT_SECONDS", 0.05)
    hang_once = [True]

    async def handle(request: httpx.Request) -> httpx.Response:
        if hang_once.pop() if hang_once else False:
            shop.requests.append(request)
            await asyncio.sleep(5)
        return await shop.handle(request)

    fetcher = Fetcher(
        session_factory,
        transport=httpx.MockTransport(handle),
        now=clock.now,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
        local_tz=UTC,
    )

    info = asyncio.run(fetcher.fetch_product(1001))

    assert info.product_no == 1001
    assert len(shop.requests) == 2
    assert clock.sleeps == [10]
    assert logged(session_factory) == [None, 200]


def test_simultaneous_requests_go_one_at_a_time(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await asyncio.gather(*(fetcher.fetch_product(1000 + n) for n in range(4)))

    asyncio.run(run())

    assert shop.max_in_flight == 1
    assert clock.sleeps == [10, 10, 10]
    gaps = [b - a for a, b in zip(shop.request_times, shop.request_times[1:], strict=False)]
    assert all(gap >= timedelta(seconds=10) for gap in gaps)


# --- 하루 상한 ---


def test_stops_at_daily_limit(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        for n in range(100):
            await fetcher.fetch_product(1000 + n)
        with pytest.raises(DailyLimitReached):
            await fetcher.fetch_product(2000)

    asyncio.run(run())

    assert len(shop.requests) == 100
    assert fetcher.requests_today() == 100


def test_daily_limit_counts_requests_before_restart(session_factory, clock, shop) -> None:
    add_logs(session_factory, clock.now() - timedelta(minutes=30), 100)
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(DailyLimitReached):
        asyncio.run(fetcher.fetch_product(1001))

    assert shop.requests == []


def test_limit_resets_on_the_next_day(session_factory, clock, shop) -> None:
    add_logs(session_factory, clock.now(), 100)
    fetcher = make_fetcher(session_factory, clock, shop)

    clock.advance(days=1)
    asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1
    assert fetcher.requests_today() == 1


def test_day_boundary_follows_local_time(session_factory, shop) -> None:
    kst = timezone(timedelta(hours=9))
    # 한국 시각 11월 30일 00:01. 23:59에 보낸 요청은 어제 것이다.
    clock = FakeClock(datetime(2026, 11, 29, 15, 1, tzinfo=UTC))
    shop.clock = clock
    add_logs(session_factory, datetime(2026, 11, 29, 14, 59, tzinfo=UTC), 100)
    fetcher = make_fetcher(session_factory, clock, shop, tz=kst)

    assert fetcher.requests_today() == 0
    asyncio.run(fetcher.fetch_product(1001))
    assert fetcher.requests_today() == 1


# --- 거절 응답 ---


@pytest.mark.parametrize("status", [403, 429, 503])
def test_refusal_stops_collection_for_the_day(session_factory, clock, shop, status) -> None:
    shop.responses.append(httpx.Response(status))
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        with pytest.raises(ShopRefused):
            await fetcher.fetch_product(1001)
        clock.advance(hours=2)
        with pytest.raises(ShopRefused):
            await fetcher.fetch_product(1002)

    asyncio.run(run())

    assert len(shop.requests) == 1
    assert fetcher.paused_today() is True
    assert logged(session_factory) == [status]


def test_refusal_still_blocks_after_restart(session_factory, clock, shop) -> None:
    add_logs(session_factory, clock.now() - timedelta(hours=1), 1, status=429)
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(ShopRefused):
        asyncio.run(fetcher.fetch_product(1001))

    assert shop.requests == []


def test_tries_again_the_day_after_a_refusal(session_factory, clock, shop) -> None:
    add_logs(session_factory, clock.now(), 1, status=403)
    fetcher = make_fetcher(session_factory, clock, shop)

    clock.advance(days=1)

    assert fetcher.paused_today() is False
    asyncio.run(fetcher.fetch_product(1001))
    assert len(shop.requests) == 1


# --- 그 밖의 응답 ---


def test_missing_product(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(404, text="<title>카페24</title>"))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(ProductNotFound):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1
    assert fetcher.paused_today() is False


def test_redirect_is_not_followed(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(302, headers={"Location": "https://example.com/"}))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1
    assert logged(session_factory) == [302]


def test_server_error_is_a_failure_without_retry(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(500))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1


def test_oversized_response_is_a_failure(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(200, content=b"a" * (2 * 1024 * 1024 + 1)))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))


def test_unreadable_page_is_a_parse_failure(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(200, text="<html><body>점검 중</body></html>"))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(ParseFailed):
        asyncio.run(fetcher.fetch_product(1001))


# --- 네트워크 오류 재시도 ---


def test_network_error_is_retried_once_after_the_interval(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.ConnectError("연결 실패"))
    fetcher = make_fetcher(session_factory, clock, shop)

    info = asyncio.run(fetcher.fetch_product(1001))

    assert info.product_no == 1001
    assert len(shop.requests) == 2
    assert clock.sleeps == [10]
    assert logged(session_factory) == [None, 200]
    assert fetcher.requests_today() == 2


def test_gives_up_after_one_retry(session_factory, clock, shop) -> None:
    shop.responses += [httpx.ConnectError("연결 실패"), httpx.ReadTimeout("시간 초과")]
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 2
    assert logged(session_factory) == [None, None]


def test_undecodable_response_is_a_failure_without_retry(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.DecodingError("압축을 풀지 못함"))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1


def test_retry_also_counts_toward_the_daily_limit(session_factory, clock, shop) -> None:
    add_logs(session_factory, clock.now() - timedelta(minutes=30), 99)
    shop.responses.append(httpx.ConnectError("연결 실패"))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(DailyLimitReached):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1
    assert fetcher.requests_today() == 100


# --- 응답 크기 ---


def padded_page(product_no: int, size: int) -> bytes:
    page = product_page(product_no).encode()
    return page + b" " * (size - len(page))


def test_response_at_the_size_limit_is_read(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(200, content=padded_page(1001, 2 * 1024 * 1024)))
    fetcher = make_fetcher(session_factory, clock, shop)

    assert asyncio.run(fetcher.fetch_product(1001)).product_no == 1001


def test_response_one_byte_over_the_limit_fails(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(200, content=padded_page(1001, 2 * 1024 * 1024 + 1)))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))


def test_compressed_response_is_refused_before_unpacking(session_factory, clock, shop) -> None:
    """작게 압축된 큰 응답이 크기 상한을 지나치지 못하게 압축 없이만 받는다."""
    bomb = gzip.compress(b"a" * (50 * 1024 * 1024))
    assert len(bomb) < 2 * 1024 * 1024
    shop.responses.append(httpx.Response(200, content=bomb, headers={"Content-Encoding": "gzip"}))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.fetch_product(1001))

    assert shop.requests[0].headers["accept-encoding"] == "identity"


# --- 거절 응답을 받은 뒤 연결이 끊긴 경우 ---


class BrokenStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        raise httpx.ReadError("연결 끊김")
        yield b""  # pragma: no cover

    async def aclose(self) -> None:
        raise httpx.ReadError("연결 끊김")


def test_refusal_counts_even_if_the_connection_breaks_afterwards(
    session_factory, clock, shop
) -> None:
    shop.responses.append(httpx.Response(403, stream=BrokenStream()))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(ShopRefused):
        asyncio.run(fetcher.fetch_product(1001))

    assert len(shop.requests) == 1
    assert logged(session_factory) == [403]
    assert fetcher.paused_today() is True


# --- 검색과 사용자가 직접 누른 요청의 간격 ---


def test_search_requests_fixed_url_and_identifies_itself(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    page = asyncio.run(fetcher.search_products("넨도로이드 미쿠"))

    assert [hit.product_no for hit in page.hits] == [1001, 1002]
    request = shop.requests[0]
    assert request.url.host == "maniahouse.co.kr"
    assert request.url.path == "/product/search.html"
    assert dict(request.url.params) == {"keyword": "넨도로이드 미쿠"}
    assert request.method == "GET"
    assert request.headers["user-agent"] == USER_AGENT
    assert logged(session_factory) == [200]


def test_search_right_after_a_request_waits_one_second(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.fetch_product(1001)
        await fetcher.search_products("미쿠")
        await fetcher.search_products("미쿠")

    asyncio.run(run())

    assert clock.sleeps == [1, 1]


def test_registration_by_the_user_waits_one_second(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.search_products("미쿠")
        await fetcher.fetch_product(1001, by_user=True)

    asyncio.run(run())

    assert clock.sleeps == [1]


def test_user_request_waits_only_for_the_remaining_time(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.search_products("미쿠")
        clock.advance(seconds=0.25)
        await fetcher.search_products("미쿠")
        clock.advance(seconds=3)
        await fetcher.search_products("미쿠")

    asyncio.run(run())

    assert clock.sleeps == [0.75]


def test_automatic_request_still_waits_ten_seconds_after_a_user_request(
    session_factory, clock, shop
) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await fetcher.search_products("미쿠")
        clock.advance(seconds=2)
        await fetcher.fetch_product(1001)

    asyncio.run(run())

    assert clock.sleeps == [8]


def test_user_request_after_restart_waits_at_most_one_second(session_factory, clock, shop) -> None:
    asyncio.run(make_fetcher(session_factory, clock, shop).fetch_product(1001))
    clock.advance(seconds=0.5)

    restarted = make_fetcher(session_factory, clock, shop)
    asyncio.run(restarted.search_products("미쿠"))

    assert clock.sleeps == [0.5]


def test_simultaneous_searches_go_one_at_a_time(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        await asyncio.gather(*(fetcher.search_products("미쿠") for _ in range(3)))

    asyncio.run(run())

    assert shop.max_in_flight == 1
    assert clock.sleeps == [1, 1]


def test_search_counts_toward_the_daily_limit(session_factory, clock, shop) -> None:
    add_logs(session_factory, clock.now(), 100)
    clock.advance(seconds=30)
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(DailyLimitReached):
        asyncio.run(fetcher.search_products("미쿠"))

    assert shop.requests == []


@pytest.mark.parametrize("status", [403, 429, 503])
def test_refused_search_stops_collection_for_the_day(session_factory, clock, shop, status) -> None:
    shop.responses.append(httpx.Response(status))
    fetcher = make_fetcher(session_factory, clock, shop)

    async def run() -> None:
        with pytest.raises(ShopRefused):
            await fetcher.search_products("미쿠")
        clock.advance(seconds=30)
        with pytest.raises(ShopRefused):
            await fetcher.fetch_product(1001, by_user=True)

    asyncio.run(run())

    assert len(shop.requests) == 1


def test_missing_search_page_is_a_failure_not_a_missing_product(
    session_factory, clock, shop
) -> None:
    shop.responses.append(httpx.Response(404))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.search_products("미쿠"))


def test_search_redirect_is_not_followed(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(302, headers={"Location": "https://example.com/"}))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(FetchFailed):
        asyncio.run(fetcher.search_products("미쿠"))

    assert len(shop.requests) == 1


def test_unreadable_search_page_is_a_parse_failure(session_factory, clock, shop) -> None:
    shop.responses.append(httpx.Response(200, text="<html><body>점검 중</body></html>"))
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(ParseFailed):
        asyncio.run(fetcher.search_products("미쿠"))


def test_unusable_keyword_is_rejected_without_a_request(session_factory, clock, shop) -> None:
    fetcher = make_fetcher(session_factory, clock, shop)

    with pytest.raises(InvalidValue):
        asyncio.run(fetcher.search_products("   "))

    assert shop.requests == []
    assert logged(session_factory) == []
