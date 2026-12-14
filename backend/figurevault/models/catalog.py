"""상품 규칙: 등록과 삭제, 목록, 상세, 상태·추적·이름·수량 변경, 결제 기록, 합계
(기획서 F-01, F-02, F-04, F-05)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased, sessionmaker

from figurevault.config import (
    FAILURES_BEFORE_FAILED,
    MAX_TRACKED_ITEMS,
    NAME_MAX_LENGTH,
    PURCHASE_DATE_MIN,
    PURCHASE_PRICE_MAX,
    PURCHASES_PER_ITEM_MAX,
    QUANTITY_MAX,
    QUANTITY_MIN,
    RECENT_CHANGE_DAYS,
    STALE_AFTER_HOURS,
)
from figurevault.db import utcnow
from figurevault.errors import (
    DuplicateItem,
    InvalidValue,
    ItemNotFound,
    PurchaseLimitReached,
    PurchaseNotFound,
    TrackingLimitReached,
)
from figurevault.localtime import local_date
from figurevault.models.item import DataStatus, Item, ItemStatus
from figurevault.models.price_snapshot import PriceSnapshot
from figurevault.models.purchase import Purchase
from figurevault.services.page_parser import ProductInfo
from figurevault.services.search_parser import SearchHit, SearchPage
from figurevault.services.shop_url import extract_product_no, normalize_keyword


class ProductFetcher(Protocol):
    async def fetch_product(self, product_no: int, *, by_user: bool = False) -> ProductInfo: ...

    async def search_products(self, keyword: str) -> SearchPage: ...

    def halted(self) -> bool: ...


@dataclass(frozen=True)
class ItemState:
    """상품과 그 가격 기록에서 뽑은 값."""

    item: Item
    # 마지막으로 수집한 가격과 품절 여부.
    price: int | None
    sold_out: bool | None
    # 등록할 때 읽은 값(가격 기록의 첫 값).
    first_price: int | None
    first_sold_out: bool | None
    # 7일 전의 값. 그때까지의 기록 가운데 마지막 것이고, 없으면 첫 값이다.
    week_ago_price: int | None
    week_ago_sold_out: bool | None
    # 기록된 최저가.
    lowest_price: int | None
    # 이 상품의 결제 기록을 더한 값.
    paid_amount: int
    data_status: DataStatus

    @property
    def change(self) -> int | None:
        """등록 때 대비 변동. 내렸으면 음수다."""
        if self.price is None or self.first_price is None:
            return None
        return self.price - self.first_price

    @property
    def cost(self) -> int:
        """마지막으로 수집한 가격에 수량을 곱한 값. 가격을 모르면 0이다."""
        return (self.price or 0) * self.item.quantity

    @property
    def remaining(self) -> int:
        """사는 데 더 들 돈. 예약 상품은 이미 낸 돈을 빼고, 0보다 작아지지 않는다."""
        if self.item.status == ItemStatus.RESERVED:
            return max(0, self.cost - self.paid_amount)
        return self.cost

    @property
    def differs(self) -> bool:
        """등록 때나 7일 전과 견줘 가격이 다르거나 품절·재입고인지 (docs/api.md 3.3)."""
        if self.price is None:
            return False
        return (
            self.price != self.first_price
            or bool(self.sold_out)
            or bool(self.first_sold_out)
            or self.price != self.week_ago_price
            or self.sold_out != self.week_ago_sold_out
        )


@dataclass(frozen=True)
class ItemPurchases:
    """상품 하나와 그 상품의 결제 기록. 낸 날이 이른 것이 앞에 온다."""

    state: ItemState
    purchases: list[Purchase]


@dataclass(frozen=True)
class ItemDetail:
    """상품 하나와 가격 기록 전체, 결제 기록. 오래된 기록이 앞에 온다."""

    state: ItemState
    history: list[PriceSnapshot]
    purchases: list[Purchase]


@dataclass(frozen=True)
class SearchResult:
    """샵 검색 결과 한 줄과, 그 상품을 이미 등록했는지."""

    hit: SearchHit
    registered: bool


@dataclass(frozen=True)
class SearchOutcome:
    keyword: str
    total: int | None
    results: list[SearchResult]


@dataclass(frozen=True)
class StatusTotal:
    """한 상태에 속한 상품의 수량과 금액.

    `amount`는 마지막으로 수집한 가격에 수량을 곱해 더한 값이고, 예약은 낸 돈을 뺀 남은
    금액이다. `paid_amount`는 그 상태인 상품의 결제 기록을 더한 값이다.
    """

    count: int
    amount: int
    paid_amount: int = 0


@dataclass(frozen=True)
class YearSpending:
    """한 해에 낸 돈. `count`는 결제 건수, `months`는 1월부터 12월까지 낸 돈이다."""

    year: int
    amount: int
    count: int
    months: tuple[int, ...]


@dataclass(frozen=True)
class Overview:
    """등록한 상품 전체를 합친 값 (기획서 F-05)."""

    by_status: dict[ItemStatus, StatusTotal]
    # 살 것(위시리스트와 예약)의 등록 때 대비 변동에 수량을 곱해 더한 값.
    wanted_change: int
    # 살 것 가운데 등록 때나 7일 전과 견줘 가격이 다르거나 품절·재입고인 상품.
    changed: list[ItemState]
    # 산 것: 예약과 보유 상품의 결제 기록을 더한 값과, 그 가운데 낸 날이 올해인 것의 합.
    owned_amount: int
    owned_this_year_amount: int
    # 결제가 있는 해의 지출. 최근 해가 앞에 온다.
    spending: list[YearSpending]
    tracked_count: int
    # 추적 중인 상품 가운데 갱신이 늦은 것과 수집이 연속 실패한 것의 수.
    stale_count: int
    failed_count: int
    # 상품들의 마지막 수집 성공 시각 가운데 가장 늦은 것. 상품이 없으면 None.
    last_fetched_at: datetime | None


class Catalog:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        fetcher: ProductFetcher,
        *,
        now: Callable[[], datetime] = utcnow,
        local_tz: tzinfo | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._fetcher = fetcher
        self._now = now
        # 오늘 날짜를 정하는 시간대. None이면 PC의 시간대다.
        self._local_tz = local_tz
        # 샵에서 가져오는 중인 상품 번호. 같은 상품을 연달아 등록하거나 한도 직전에
        # 여러 개를 한꺼번에 등록해도 샵에 헛요청이 나가지 않게 한다.
        self._registering: set[int] = set()

    def list_items(self) -> list[ItemState]:
        """최근에 등록한 상품이 앞에 온다."""
        with self._session_factory() as session:
            return self._states(session)

    def get(self, item_id: int) -> ItemDetail:
        """상품 하나와 가격 기록 전체, 결제 기록. 저장된 값만 읽는다."""
        with self._session_factory() as session:
            state = self._state_of(session, item_id)
            history = select(PriceSnapshot).where(PriceSnapshot.item_id == item_id)
            history = history.order_by(PriceSnapshot.fetched_at, PriceSnapshot.id)
            return ItemDetail(
                state=state,
                history=list(session.scalars(history)),
                purchases=_purchases_of(session, item_id),
            )

    def tracked_count(self) -> int:
        with self._session_factory() as session:
            return _tracked_count(session)

    def overview(self) -> Overview:
        """상태별 수량과 금액. 저장된 값만 더하고 샵에는 묻지 않는다.

        품절인 상품도 마지막으로 수집한 가격으로 더한다. 가격을 모르는 상품은 수량에만 넣는다.
        산 것은 예약과 보유 상품의 결제 기록을 더한다. 예약 상품이 낸 돈은 살 것에서 뺀다.
        """
        with self._session_factory() as session:
            states = self._states(session)
            paid = (
                select(Purchase)
                .join(Item, Item.id == Purchase.item_id)
                .where(Item.status.in_([ItemStatus.RESERVED, ItemStatus.OWNED]))
            )
            payments = list(session.scalars(paid))

        by_status = {status: _status_total(states, status) for status in ItemStatus}
        wanted = [state for state in states if state.item.status != ItemStatus.OWNED]
        spending = _spending_by_year(payments)
        this_year = self._today().year
        fetched = [
            state.item.last_fetch_success_at
            for state in states
            if state.item.last_fetch_success_at is not None
        ]
        return Overview(
            by_status=by_status,
            wanted_change=sum((state.change or 0) * state.item.quantity for state in wanted),
            changed=[state for state in wanted if state.differs],
            owned_amount=sum(payment.amount for payment in payments),
            owned_this_year_amount=sum(year.amount for year in spending if year.year == this_year),
            spending=spending,
            tracked_count=sum(1 for state in states if state.item.tracking),
            stale_count=sum(1 for state in states if state.data_status == DataStatus.STALE),
            failed_count=sum(1 for state in states if state.data_status == DataStatus.FAILED),
            last_fetched_at=max(fetched, default=None),
        )

    async def search(self, keyword: str) -> SearchOutcome:
        """샵에서 이름으로 찾는다. 샵에는 요청을 한 번만 보내고 결과는 저장하지 않는다."""
        cleaned = normalize_keyword(keyword)
        page = await self._fetcher.search_products(cleaned)

        numbers = [hit.product_no for hit in page.hits]
        registered: set[int] = set()
        if numbers:
            with self._session_factory() as session:
                query = select(Item.product_no).where(Item.product_no.in_(numbers))
                registered = set(session.scalars(query))
        # 가져오는 중인 상품도 등록된 것으로 보여 준다.
        registered |= self._registering
        return SearchOutcome(
            keyword=cleaned,
            total=page.total,
            results=[
                SearchResult(hit=hit, registered=hit.product_no in registered) for hit in page.hits
            ],
        )

    async def register(self, url: str) -> ItemState:
        """상품 주소로 등록한다. 샵에는 요청을 한 번만 보낸다."""
        product_no = extract_product_no(url)

        # 이미 등록한 상품과 추적 한도는 샵에 요청을 보내기 전에 거절한다.
        # 가져오는 중인 상품도 등록된 것으로 센다.
        if product_no in self._registering:
            raise DuplicateItem()
        with self._session_factory() as session:
            _ensure_can_register(session, product_no, pending=len(self._registering))

        self._registering.add(product_no)
        try:
            # 등록은 사용자가 직접 누른 요청이다.
            info = await self._fetcher.fetch_product(product_no, by_user=True)
        finally:
            self._registering.discard(product_no)

        fetched_at = self._now()
        with self._session_factory() as session:
            # 가져오는 동안 추적을 다시 켠 상품이 있어 한도가 찼을 수 있다.
            _ensure_can_register(session, product_no, pending=len(self._registering))
            item = Item(
                product_no=info.product_no,
                name=info.name,
                image_url=info.image_url,
                status=ItemStatus.WISHLIST,
                tracking=True,
                last_fetch_success_at=fetched_at,
                # 등록도 그날의 수집으로 센다. 같은 날 다시 수집하지 않는다.
                last_fetch_attempt_at=fetched_at,
                consecutive_failures=0,
                created_at=fetched_at,
            )
            session.add(item)
            try:
                session.flush()
            except IntegrityError:
                raise DuplicateItem() from None
            snapshot = PriceSnapshot(
                item_id=item.id, fetched_at=fetched_at, price=info.price, sold_out=info.sold_out
            )
            session.add(snapshot)
            session.commit()
            return self._state_of(session, item.id)

    def update(
        self,
        item_id: int,
        *,
        name: str | None = None,
        status: ItemStatus | None = None,
        tracking: bool | None = None,
        quantity: int | None = None,
    ) -> ItemState:
        """넘긴 값만 바꾼다. None은 바꾸지 않는다는 뜻이다."""
        with self._session_factory() as session:
            item = session.get(Item, item_id)
            if item is None:
                raise ItemNotFound()

            if name is not None:
                cleaned = name.strip()
                if not cleaned or len(cleaned) > NAME_MAX_LENGTH:
                    raise InvalidValue("상품명 길이")
                item.name = cleaned

            # 보유로 바꾸면 추적을 끈다. 같은 요청에서 추적 값을 직접 정했으면 그 값을 따른다.
            if status is not None and status != item.status:
                if status == ItemStatus.OWNED and tracking is None:
                    tracking = False
                item.status = status

            if tracking is not None and tracking != item.tracking:
                # 가져오는 중인 등록도 자리를 차지한 것으로 센다.
                pending = len(self._registering)
                if tracking and _tracked_count(session) + pending >= MAX_TRACKED_ITEMS:
                    raise TrackingLimitReached()
                item.tracking = tracking

            if quantity is not None:
                if not QUANTITY_MIN <= quantity <= QUANTITY_MAX:
                    raise InvalidValue("수량 범위")
                item.quantity = quantity

            session.commit()
            return self._state_of(session, item.id)

    def delete(self, item_id: int) -> None:
        """상품과 그 상품의 가격 기록, 결제 기록을 함께 지운다. 되돌릴 수 없다.

        딸린 기록은 DB가 함께 지운다(ON DELETE CASCADE). 샵에 보낸 요청 기록은 그대로다.
        """
        with self._session_factory() as session:
            item = session.get(Item, item_id)
            if item is None:
                raise ItemNotFound()
            session.delete(item)
            session.commit()

    def add_purchase(self, item_id: int, *, amount: int, paid_on: date) -> ItemPurchases:
        """결제 한 건을 더한다. 상태와 상관없이 저장한다."""
        if not 0 <= amount <= PURCHASE_PRICE_MAX:
            raise InvalidValue("낸 돈 범위")
        if not PURCHASE_DATE_MIN <= paid_on <= self._today():
            raise InvalidValue("낸 날 범위")
        with self._session_factory() as session:
            if session.get(Item, item_id) is None:
                raise ItemNotFound()
            count = session.scalar(
                select(func.count(Purchase.id)).where(Purchase.item_id == item_id)
            )
            if (count or 0) >= PURCHASES_PER_ITEM_MAX:
                raise PurchaseLimitReached()
            session.add(
                Purchase(item_id=item_id, amount=amount, paid_on=paid_on, created_at=self._now())
            )
            session.commit()
            return self._purchases(session, item_id)

    def remove_purchase(self, item_id: int, purchase_id: int) -> ItemPurchases:
        """결제 한 건을 지운다. 다른 상품의 결제 기록은 지우지 않는다."""
        with self._session_factory() as session:
            if session.get(Item, item_id) is None:
                raise ItemNotFound()
            purchase = session.get(Purchase, purchase_id)
            if purchase is None or purchase.item_id != item_id:
                raise PurchaseNotFound()
            session.delete(purchase)
            session.commit()
            return self._purchases(session, item_id)

    def _purchases(self, session: Session, item_id: int) -> ItemPurchases:
        return ItemPurchases(
            state=self._state_of(session, item_id), purchases=_purchases_of(session, item_id)
        )

    def _today(self) -> date:
        """PC의 현지 날짜."""
        return local_date(self._now(), self._local_tz)

    def _states(self, session: Session, *conditions) -> list[ItemState]:
        """상품마다 마지막·첫·7일 전의 값, 최저가, 낸 돈을 붙인다. 최근에 등록한 상품이 앞에 온다.

        가격 기록은 추가만 하므로 id가 큰 것이 나중 기록이다.
        """
        now = self._now()
        facts = (
            select(
                PriceSnapshot.item_id.label("item_id"),
                func.min(PriceSnapshot.id).label("first_id"),
                func.max(PriceSnapshot.id).label("last_id"),
                func.min(PriceSnapshot.price).label("lowest_price"),
            )
            .group_by(PriceSnapshot.item_id)
            .subquery()
        )
        # 7일 전까지의 기록 가운데 마지막 것.
        before = (
            select(
                PriceSnapshot.item_id.label("item_id"),
                func.max(PriceSnapshot.id).label("week_ago_id"),
            )
            .where(PriceSnapshot.fetched_at <= now - timedelta(days=RECENT_CHANGE_DAYS))
            .group_by(PriceSnapshot.item_id)
            .subquery()
        )
        paid = (
            select(
                Purchase.item_id.label("item_id"),
                func.sum(Purchase.amount).label("paid_amount"),
            )
            .group_by(Purchase.item_id)
            .subquery()
        )
        first = aliased(PriceSnapshot)
        last = aliased(PriceSnapshot)
        week_ago = aliased(PriceSnapshot)
        query = (
            select(Item, last, first, week_ago, facts.c.lowest_price, paid.c.paid_amount)
            .outerjoin(facts, facts.c.item_id == Item.id)
            .outerjoin(last, last.id == facts.c.last_id)
            .outerjoin(first, first.id == facts.c.first_id)
            .outerjoin(before, before.c.item_id == Item.id)
            .outerjoin(week_ago, week_ago.id == before.c.week_ago_id)
            .outerjoin(paid, paid.c.item_id == Item.id)
            .where(*conditions)
            .order_by(Item.created_at.desc(), Item.id.desc())
        )
        halted = self._fetcher.halted()
        states = []
        for item, latest, earliest, earlier, lowest_price, paid_amount in session.execute(query):
            # 등록한 지 7일이 안 된 상품은 첫 값과 견준다.
            earlier = earlier or earliest
            states.append(
                ItemState(
                    item=item,
                    price=None if latest is None else latest.price,
                    sold_out=None if latest is None else latest.sold_out,
                    first_price=None if earliest is None else earliest.price,
                    first_sold_out=None if earliest is None else earliest.sold_out,
                    week_ago_price=None if earlier is None else earlier.price,
                    week_ago_sold_out=None if earlier is None else earlier.sold_out,
                    lowest_price=lowest_price,
                    paid_amount=paid_amount or 0,
                    data_status=_data_status(item, now=now, halted=halted),
                )
            )
        return states

    def _state_of(self, session: Session, item_id: int) -> ItemState:
        states = self._states(session, Item.id == item_id)
        if not states:
            raise ItemNotFound()
        return states[0]


def _data_status(item: Item, *, now: datetime, halted: bool) -> DataStatus:
    """가격 기록의 상태 (기획서 4장). 추적을 꺼 둔 상품은 수집하지 않으므로 따지지 않는다."""
    if not item.tracking:
        return DataStatus.UNTRACKED
    if halted:
        return DataStatus.HALTED
    if item.consecutive_failures >= FAILURES_BEFORE_FAILED:
        return DataStatus.FAILED
    last_success = item.last_fetch_success_at
    if last_success is None or now - last_success > timedelta(hours=STALE_AFTER_HOURS):
        return DataStatus.STALE
    return DataStatus.OK


def _purchases_of(session: Session, item_id: int) -> list[Purchase]:
    """낸 날이 이른 것이 앞에 오고, 같은 날이면 먼저 적은 것이 앞이다."""
    query = (
        select(Purchase).where(Purchase.item_id == item_id).order_by(Purchase.paid_on, Purchase.id)
    )
    return list(session.scalars(query))


def _status_total(states: list[ItemState], status: ItemStatus) -> StatusTotal:
    mine = [state for state in states if state.item.status == status]
    return StatusTotal(
        count=sum(state.item.quantity for state in mine),
        amount=sum(state.remaining for state in mine),
        paid_amount=sum(state.paid_amount for state in mine),
    )


def _spending_by_year(payments: list[Purchase]) -> list[YearSpending]:
    """결제 기록을 낸 날의 해와 달로 나눠 더한다."""
    months_by_year: dict[int, list[int]] = {}
    count_by_year: dict[int, int] = {}
    for payment in payments:
        year = payment.paid_on.year
        months = months_by_year.setdefault(year, [0] * 12)
        months[payment.paid_on.month - 1] += payment.amount
        count_by_year[year] = count_by_year.get(year, 0) + 1
    return [
        YearSpending(
            year=year,
            amount=sum(months_by_year[year]),
            count=count_by_year[year],
            months=tuple(months_by_year[year]),
        )
        for year in sorted(months_by_year, reverse=True)
    ]


def _tracked_count(session: Session) -> int:
    query = select(func.count(Item.id)).where(Item.tracking.is_(True))
    return session.scalar(query) or 0


def _ensure_can_register(session: Session, product_no: int, *, pending: int) -> None:
    """`pending`은 지금 샵에서 가져오는 중인 다른 등록의 수다."""
    exists = session.scalar(select(Item.id).where(Item.product_no == product_no))
    if exists is not None:
        raise DuplicateItem()
    if _tracked_count(session) + pending >= MAX_TRACKED_ITEMS:
        raise TrackingLimitReached()
