"""하루 1회 수집 규칙 (기획서 F-03, 5.2).

추적 중인 상품을 하루에 한 번, 새벽 4시 이후에 수집한다. 하루는 PC의 현지 날짜로 세고,
등록도 그날의 수집으로 센다. 그 시각에 꺼져 있었으면 다음에 켰을 때 수집한다.

요청 간격, 하루 상한, 거절 응답 뒤의 중지는 수집기(services/fetcher.py)가 강제한다.
여기서는 어느 상품을 수집할지와 결과를 어떻게 기록할지만 정한다.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from typing import Protocol

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from figurevault.config import COLLECTION_HOUR, DAILY_REQUEST_LIMIT, UNREACHABLE_RETRY_MINUTES
from figurevault.db import utcnow
from figurevault.errors import (
    AppError,
    CollectionHalted,
    DailyLimitReached,
    ShopRefused,
    ShopUnreachable,
)
from figurevault.localtime import local_day_end, local_day_start
from figurevault.models.item import Item, ItemStatus
from figurevault.models.price_snapshot import PriceSnapshot
from figurevault.services.page_parser import ProductInfo


class CollectingFetcher(Protocol):
    async def fetch_product(
        self,
        product_no: int,
        *,
        by_user: bool = False,
        before_send: Callable[[], None] | None = None,
    ) -> ProductInfo: ...

    def requests_today(self) -> int: ...

    def paused_today(self) -> bool: ...

    def halted(self) -> bool: ...


@dataclass(frozen=True)
class PriceEvent:
    """수집에서 알아챈 반가운 변화: 살 것의 가격이 내렸거나 품절이 풀림 (기획서 F-07)."""

    item_id: int
    name: str
    price: int
    # 바로 앞 기록보다 내린 금액. 내리지 않았으면 0이다.
    dropped_by: int
    restocked: bool


@dataclass(frozen=True)
class CollectionRun:
    """수집 한 번의 결과."""

    collected: int = 0
    failed: int = 0
    # 거절 응답, 하루 상한, 중지 상태, 끊긴 네트워크 때문에 수집할 상품을 남겨 두고 멈췄는지.
    stopped: bool = False
    # 이번 수집에서 요청을 보내다가 멈췄다면 그 이유. 실행 창에 남기는 데만 쓴다.
    cause: str | None = field(default=None, compare=False)
    # 이번 수집에서 가격이 내렸거나 품절이 풀린 살 것. 알림을 띄우는 데 쓴다.
    events: tuple[PriceEvent, ...] = field(default=(), compare=False)


STOPPED_BY_REFUSAL = "refused"
STOPPED_BY_LIMIT = "limit"
STOPPED_BY_HALT = "halted"
STOPPED_UNREACHABLE = "unreachable"


@dataclass(frozen=True)
class _Recorded:
    """가격 기록을 더했다는 표시와, 그때 알아챈 변화."""

    event: PriceEvent | None


class _NoLongerDue(Exception):
    """차례를 기다리는 사이에 수집할 상품이 아니게 됨. 요청을 보내지 않는다."""


class _Claim:
    """수집기가 요청을 보내기 바로 전에 부르는 것. 불렸는지를 기억한다."""

    def __init__(self, mark: Callable[[int, int], None], item_id: int, product_no: int) -> None:
        self._mark = mark
        self._item_id = item_id
        self._product_no = product_no
        self.made = False

    def __call__(self) -> None:
        self._mark(self._item_id, self._product_no)
        self.made = True


class PriceCollection:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        fetcher: CollectingFetcher,
        *,
        now: Callable[[], datetime] = utcnow,
        monotonic: Callable[[], float] = time.monotonic,
        local_tz: tzinfo | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._fetcher = fetcher
        self._now = now
        self._monotonic = monotonic
        self._local_tz = local_tz
        # 샵에 연결하지 못해 쉬는 중이면 다시 시도할 수 있는 때(단조 시계). PC 시계가 바뀌어도
        # 쉬는 시간이 늘거나 줄지 않는다.
        self._retry_at: float | None = None

    def due_items(self) -> list[tuple[int, int]]:
        """지금 수집할 상품의 (id, 상품 번호). 오래 수집하지 못한 상품이 앞에 온다."""
        return [(item_id, product_no) for item_id, product_no, _ in self._due()]

    async def collect_due(self) -> CollectionRun:
        """수집할 상품을 한 건씩 차례로 수집한다. 샵이 거절하면 그 자리에서 멈춘다."""
        due = self._due()
        if not due:
            return CollectionRun()
        if not self._may_request():
            return CollectionRun(stopped=True)

        collected = failed = 0
        events: list[PriceEvent] = []

        def stopped(cause: str) -> CollectionRun:
            return CollectionRun(
                collected=collected,
                failed=failed,
                stopped=True,
                cause=cause,
                events=tuple(events),
            )

        for item_id, product_no, attempted_before in due:
            claim = _Claim(self._claim, item_id, product_no)
            try:
                info = await self._fetcher.fetch_product(product_no, before_send=claim)
            except _NoLongerDue:
                continue
            # 아래 셋은 상품의 문제가 아니다. 실패로 세지 않고, 남은 상품에도 요청하지 않는다.
            except ShopRefused:
                return stopped(STOPPED_BY_REFUSAL)
            except CollectionHalted:
                return stopped(STOPPED_BY_HALT)
            except DailyLimitReached:
                return stopped(STOPPED_BY_LIMIT)
            except ShopUnreachable:
                # 요청이 샵에 닿지 않았다. 상품의 실패도 오늘의 시도도 아니므로 되돌려 두고,
                # 한동안 쉰 뒤에 다시 시도한다. 네트워크가 끊긴 채로 하루 상한을 다 쓰지 않는다.
                self._release(item_id, product_no, attempted_before)
                self._retry_at = self._monotonic() + UNREACHABLE_RETRY_MINUTES * 60
                return stopped(STOPPED_UNREACHABLE)
            except AppError:
                if self._record_failure(item_id, product_no, attempted=claim.made):
                    failed += 1
            else:
                recorded = self._record_success(item_id, product_no, info, attempted=claim.made)
                # 응답을 기다리는 사이에 상품이 지워졌으면 응답을 버린다. 수집한 것으로 세지 않는다.
                if recorded is None:
                    continue
                if recorded.event is not None:
                    events.append(recorded.event)
                collected += 1
        return CollectionRun(collected=collected, failed=failed, events=tuple(events))

    def _due(self) -> list[tuple[int, int, datetime | None]]:
        """(id, 상품 번호, 마지막으로 시도한 시각)."""
        condition = self._due_condition()
        if condition is None:
            return []
        query = (
            select(Item.id, Item.product_no, Item.last_fetch_attempt_at)
            .where(condition)
            .order_by(Item.last_fetch_attempt_at, Item.id)
        )
        with self._session_factory() as session:
            return [tuple(row) for row in session.execute(query)]

    def _due_condition(self):
        """수집할 상품을 고르는 조건. 아직 수집 시각 전이면 None."""
        now = self._now()
        if now.astimezone(self._local_tz).hour < COLLECTION_HOUR:
            return None
        day_start = local_day_start(now, self._local_tz)
        day_end = local_day_end(now, self._local_tz)
        not_attempted_today = or_(
            Item.last_fetch_attempt_at.is_(None),
            Item.last_fetch_attempt_at < day_start,
            # PC 시계가 앞서 있을 때 남은 시각. 시계를 바로잡은 뒤에 그 날짜가 될 때까지
            # 수집이 멈추지 않게, 오늘보다 뒤의 시각은 시도하지 않은 것으로 본다.
            Item.last_fetch_attempt_at >= day_end,
        )
        return Item.tracking.is_(True) & not_attempted_today

    def _may_request(self) -> bool:
        """보내 봐야 수집기가 막을 요청이면 시작하지 않는다."""
        if self._retry_at is not None:
            if self._monotonic() < self._retry_at:
                return False
            self._retry_at = None
        if self._fetcher.halted() or self._fetcher.paused_today():
            return False
        return self._fetcher.requests_today() < DAILY_REQUEST_LIMIT

    def _claim(self, item_id: int, product_no: int) -> None:
        """요청을 보내기 바로 전에 부른다. 오늘 이 상품을 시도했다고 남긴다.

        응답을 받은 뒤가 아니라 보내는 순간에 남겨야, 요청 도중에 프로그램이 꺼졌다 켜져도
        같은 날 다시 요청하지 않는다. 차례를 기다리는 사이에 추적이 꺼졌거나, 상품이 지워졌거나,
        날짜가 바뀌어 수집 시각 전이 됐으면 요청을 보내지 않는다.
        """
        condition = self._due_condition()
        with self._session_factory() as session:
            item = None
            if condition is not None:
                item = session.scalar(
                    select(Item)
                    .where(Item.id == item_id)
                    .where(Item.product_no == product_no)
                    .where(condition)
                )
            if item is None:
                raise _NoLongerDue()
            item.last_fetch_attempt_at = self._now()
            session.commit()

    def _release(self, item_id: int, product_no: int, attempted_before: datetime | None) -> None:
        """보내려던 요청이 샵에 닿지 않았을 때, 시도한 시각을 앞의 값으로 되돌린다."""
        with self._session_factory() as session:
            item = _same_item(session, item_id, product_no)
            if item is not None:
                item.last_fetch_attempt_at = attempted_before
                session.commit()

    def _record_success(
        self, item_id: int, product_no: int, info: ProductInfo, *, attempted: bool
    ) -> _Recorded | None:
        """가격 기록을 더하고, 알릴 만한 변화가 있으면 함께 돌려준다. 상품이 없어졌으면 None.

        `attempted`는 요청을 보낼 때 시도한 시각을 이미 남겼는지다. 수집기는 늘 보내기 전에
        알려 주므로 보통 참이다. 알려 주지 않는 수집기를 끼웠더라도 같은 날 다시 요청하지 않게,
        그때는 여기서 남긴다.
        """
        fetched_at = self._now()
        with self._session_factory() as session:
            item = _same_item(session, item_id, product_no)
            if item is None:
                return None
            previous = session.scalar(
                select(PriceSnapshot)
                .where(PriceSnapshot.item_id == item.id)
                .order_by(PriceSnapshot.id.desc())
                .limit(1)
            )
            # 가격 기록은 추가만 한다. 상품명과 이미지는 사용자가 고쳤을 수 있어 건드리지 않는다.
            session.add(
                PriceSnapshot(
                    item_id=item.id, fetched_at=fetched_at, price=info.price, sold_out=info.sold_out
                )
            )
            item.last_fetch_success_at = fetched_at
            item.consecutive_failures = 0
            if not attempted:
                item.last_fetch_attempt_at = fetched_at
            session.commit()
            return _Recorded(event=_price_event(item, previous, info))

    def _record_failure(self, item_id: int, product_no: int, *, attempted: bool) -> bool:
        """실패를 센다. 상품이 없어졌으면 세지 않고 False를 돌려준다."""
        with self._session_factory() as session:
            item = _same_item(session, item_id, product_no)
            if item is None:
                return False
            item.consecutive_failures += 1
            if not attempted:
                item.last_fetch_attempt_at = self._now()
            session.commit()
            return True


def _same_item(session: Session, item_id: int, product_no: int) -> Item | None:
    """요청을 보낸 그 상품일 때만 돌려준다.

    응답을 기다리는 사이에 상품이 지워졌을 수 있다. SQLite는 지운 상품의 id를 새 상품에 다시
    줄 수 있어서, id만 보면 다른 상품에 가격을 기록하게 된다. 상품 번호까지 같아야 같은 상품이다.
    """
    item = session.get(Item, item_id)
    if item is None or item.product_no != product_no:
        return None
    return item


def _price_event(
    item: Item, previous: PriceSnapshot | None, info: ProductInfo
) -> PriceEvent | None:
    """살 것(위시리스트, 예약)의 가격이 바로 앞 기록보다 내렸거나 품절이 풀렸을 때만.

    지금 품절인 상품은 가격이 내렸어도 살 수 없으므로 알리지 않는다.
    """
    if previous is None or item.status == ItemStatus.OWNED or info.sold_out:
        return None
    dropped_by = max(0, previous.price - info.price)
    restocked = previous.sold_out and not info.sold_out
    if not dropped_by and not restocked:
        return None
    return PriceEvent(
        item_id=item.id,
        name=item.name,
        price=info.price,
        dropped_by=dropped_by,
        restocked=restocked,
    )
