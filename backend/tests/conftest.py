from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session, sessionmaker

from figurevault.config import Settings
from figurevault.db import create_db_engine, make_session_factory, run_migrations
from figurevault.services.fetcher import Fetcher
from tests.pages import product_page, search_page

START = datetime(2026, 11, 30, 3, 0, 0, tzinfo=UTC)


class FakeClock:
    """시계와 대기 함수를 대신한다. 기다린 만큼 시각이 흐른다."""

    def __init__(self, start: datetime = START) -> None:
        self.current = start
        self.elapsed = 1000.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        """PC의 시계. 사용자가 바꾸거나 동기화로 뛸 수 있다."""
        return self.current

    def monotonic(self) -> float:
        """뒤로 가지 않는 시계."""
        return self.elapsed

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        # timedelta를 거치면 100만분의 1초보다 작은 대기가 버려져 시계가 가지 않는다.
        # 뒤로 가지 않는 시계에는 초를 그대로 더한다.
        self.current += timedelta(seconds=seconds)
        self.elapsed += seconds

    def advance(self, **kwargs) -> None:
        """시간이 흐른다. 두 시계가 함께 간다."""
        delta = timedelta(**kwargs)
        self.current += delta
        self.elapsed += delta.total_seconds()

    def set_pc_clock(self, **kwargs) -> None:
        """PC의 시계만 바뀐다. 실제 시간은 흐르지 않는다."""
        self.current += timedelta(**kwargs)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "static")


@pytest.fixture
def session_factory(settings: Settings) -> Iterator[sessionmaker[Session]]:
    settings.data_dir.mkdir(parents=True)
    engine = create_db_engine(settings.db_url)
    run_migrations(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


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
        # 걸어 두면 풀릴 때까지 응답하지 않는다. 요청 도중에 꺼지는 장면을 만들 때 쓴다.
        self.gate: asyncio.Event | None = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.request_times.append(self.clock.now())
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        await asyncio.sleep(0)
        if self.gate is not None:
            await self.gate.wait()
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
