"""상품 규칙: 등록, 목록, 상태·추적·이름 변경 (README F-01, F-02)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from figurevault.config import MAX_TRACKED_ITEMS, NAME_MAX_LENGTH
from figurevault.db import utcnow
from figurevault.errors import (
    DuplicateItem,
    InvalidValue,
    ItemNotFound,
    TrackingLimitReached,
)
from figurevault.models.item import Item, ItemStatus
from figurevault.models.price_snapshot import PriceSnapshot
from figurevault.services.page_parser import ProductInfo
from figurevault.services.search_parser import SearchHit, SearchPage
from figurevault.services.shop_url import extract_product_no, normalize_keyword


class ProductFetcher(Protocol):
    async def fetch_product(self, product_no: int, *, by_user: bool = False) -> ProductInfo: ...

    async def search_products(self, keyword: str) -> SearchPage: ...


@dataclass(frozen=True)
class ItemState:
    """상품과 마지막으로 수집한 가격."""

    item: Item
    price: int | None
    sold_out: bool | None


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
    """한 상태에 속한 상품의 수와, 마지막으로 수집한 가격의 합."""

    count: int
    amount: int


@dataclass(frozen=True)
class Overview:
    """등록한 상품 전체를 합친 값 (README F-05)."""

    by_status: dict[ItemStatus, StatusTotal]
    tracked_count: int
    # 상품들의 마지막 수집 성공 시각 가운데 가장 늦은 것. 상품이 없으면 None.
    last_fetched_at: datetime | None


class Catalog:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        fetcher: ProductFetcher,
        *,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session_factory = session_factory
        self._fetcher = fetcher
        self._now = now
        # 샵에서 가져오는 중인 상품 번호. 같은 상품을 연달아 등록하거나 한도 직전에
        # 여러 개를 한꺼번에 등록해도 샵에 헛요청이 나가지 않게 한다.
        self._registering: set[int] = set()

    def list_items(self) -> list[ItemState]:
        """최근에 등록한 상품이 앞에 온다."""
        latest_ids = select(func.max(PriceSnapshot.id)).group_by(PriceSnapshot.item_id)
        query = (
            select(Item, PriceSnapshot)
            .outerjoin(
                PriceSnapshot,
                (PriceSnapshot.item_id == Item.id) & PriceSnapshot.id.in_(latest_ids),
            )
            .order_by(Item.created_at.desc(), Item.id.desc())
        )
        with self._session_factory() as session:
            return [_state(item, snapshot) for item, snapshot in session.execute(query)]

    def tracked_count(self) -> int:
        with self._session_factory() as session:
            return _tracked_count(session)

    def overview(self) -> Overview:
        """상태별 상품 수와 가격 합. 저장된 값만 더하고 샵에는 묻지 않는다.

        품절인 상품도 마지막으로 수집한 가격으로 더한다. 가격을 모르는 상품은 수에만 넣는다.
        """
        states = self.list_items()
        by_status = {
            status: StatusTotal(
                count=sum(1 for state in states if state.item.status == status),
                amount=sum(state.price or 0 for state in states if state.item.status == status),
            )
            for status in ItemStatus
        }
        fetched = [
            state.item.last_fetch_success_at
            for state in states
            if state.item.last_fetch_success_at is not None
        ]
        return Overview(
            by_status=by_status,
            tracked_count=sum(1 for state in states if state.item.tracking),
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
            return _state(item, snapshot)

    def update(
        self,
        item_id: int,
        *,
        name: str | None = None,
        status: ItemStatus | None = None,
        tracking: bool | None = None,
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

            session.commit()
            return _state(item, _latest_snapshot(session, item.id))


def _state(item: Item, snapshot: PriceSnapshot | None) -> ItemState:
    if snapshot is None:
        return ItemState(item=item, price=None, sold_out=None)
    return ItemState(item=item, price=snapshot.price, sold_out=snapshot.sold_out)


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


def _latest_snapshot(session: Session, item_id: int) -> PriceSnapshot | None:
    query = (
        select(PriceSnapshot)
        .where(PriceSnapshot.item_id == item_id)
        .order_by(PriceSnapshot.id.desc())
        .limit(1)
    )
    return session.scalar(query)
