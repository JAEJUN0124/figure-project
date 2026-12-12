"""하루 1회 수집 규칙 (기획서 F-03, 5.2).

추적 중인 상품을 하루에 한 번, 새벽 4시 이후에 수집한다. 하루는 PC의 현지 날짜로 세고,
등록도 그날의 수집으로 센다. 그 시각에 꺼져 있었으면 다음에 켰을 때 수집한다.

요청 간격, 하루 상한, 거절 응답 뒤의 중지는 수집기(services/fetcher.py)가 강제한다.
여기서는 어느 상품을 수집할지와 결과를 어떻게 기록할지만 정한다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Protocol

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from figurevault.config import COLLECTION_HOUR, DAILY_REQUEST_LIMIT
from figurevault.db import utcnow
from figurevault.errors import AppError, CollectionHalted, DailyLimitReached, ShopRefused
from figurevault.models.item import Item
from figurevault.models.price_snapshot import PriceSnapshot
from figurevault.services.page_parser import ProductInfo


class CollectingFetcher(Protocol):
    async def fetch_product(self, product_no: int, *, by_user: bool = False) -> ProductInfo: ...

    def requests_today(self) -> int: ...

    def paused_today(self) -> bool: ...

    def halted(self) -> bool: ...


@dataclass(frozen=True)
class CollectionRun:
    """수집 한 번의 결과."""

    collected: int = 0
    failed: int = 0
    # 거절 응답, 하루 상한, 중지 상태 때문에 수집할 상품을 남겨 두고 멈췄는지.
    stopped: bool = False


class PriceCollection:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        fetcher: CollectingFetcher,
        *,
        now: Callable[[], datetime] = utcnow,
        local_tz: tzinfo | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._fetcher = fetcher
        self._now = now
        self._local_tz = local_tz

    def due_items(self) -> list[tuple[int, int]]:
        """지금 수집할 상품의 (id, 상품 번호). 오래 수집하지 못한 상품이 앞에 온다."""
        day_start = self._collecting_day_start()
        if day_start is None:
            return []
        query = (
            select(Item.id, Item.product_no)
            .where(Item.tracking.is_(True))
            .where(_not_attempted_since(day_start))
            .order_by(Item.last_fetch_attempt_at, Item.id)
        )
        with self._session_factory() as session:
            return [(item_id, product_no) for item_id, product_no in session.execute(query)]

    async def collect_due(self) -> CollectionRun:
        """수집할 상품을 한 건씩 차례로 수집한다. 샵이 거절하면 그 자리에서 멈춘다."""
        due = self.due_items()
        if not due:
            return CollectionRun()
        if not self._may_request():
            return CollectionRun(stopped=True)

        collected = failed = 0
        for item_id, product_no in due:
            # 차례를 기다리는 동안 추적을 껐을 수 있다.
            if not self._still_due(item_id):
                continue
            try:
                info = await self._fetcher.fetch_product(product_no)
            except (ShopRefused, CollectionHalted, DailyLimitReached):
                # 상품의 문제가 아니다. 실패로 세지 않고, 남은 상품에도 요청하지 않는다.
                return CollectionRun(collected=collected, failed=failed, stopped=True)
            except AppError:
                self._record_failure(item_id)
                failed += 1
            else:
                self._record_success(item_id, info)
                collected += 1
        return CollectionRun(collected=collected, failed=failed)

    def _collecting_day_start(self) -> datetime | None:
        """오늘(PC의 현지 날짜)이 시작한 시각. 아직 수집 시각 전이면 None."""
        local_now = self._now().astimezone(self._local_tz)
        if local_now.hour < COLLECTION_HOUR:
            return None
        return local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)

    def _may_request(self) -> bool:
        """보내 봐야 수집기가 막을 요청이면 시작하지 않는다."""
        if self._fetcher.halted() or self._fetcher.paused_today():
            return False
        return self._fetcher.requests_today() < DAILY_REQUEST_LIMIT

    def _still_due(self, item_id: int) -> bool:
        day_start = self._collecting_day_start()
        if day_start is None:
            return False
        query = (
            select(Item.id)
            .where(Item.id == item_id)
            .where(Item.tracking.is_(True))
            .where(_not_attempted_since(day_start))
        )
        with self._session_factory() as session:
            return session.scalar(query) is not None

    def _record_success(self, item_id: int, info: ProductInfo) -> None:
        fetched_at = self._now()
        with self._session_factory() as session:
            item = session.get(Item, item_id)
            if item is None:
                return
            # 가격 기록은 추가만 한다. 상품명과 이미지는 사용자가 고쳤을 수 있어 건드리지 않는다.
            session.add(
                PriceSnapshot(
                    item_id=item.id, fetched_at=fetched_at, price=info.price, sold_out=info.sold_out
                )
            )
            item.last_fetch_success_at = fetched_at
            item.last_fetch_attempt_at = fetched_at
            item.consecutive_failures = 0
            session.commit()

    def _record_failure(self, item_id: int) -> None:
        with self._session_factory() as session:
            item = session.get(Item, item_id)
            if item is None:
                return
            # 시도한 시각을 남겨, 프로그램을 다시 켜도 오늘은 다시 요청하지 않는다.
            item.last_fetch_attempt_at = self._now()
            item.consecutive_failures += 1
            session.commit()


def _not_attempted_since(day_start: datetime):
    return or_(Item.last_fetch_attempt_at.is_(None), Item.last_fetch_attempt_at < day_start)
