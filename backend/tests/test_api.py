"""API가 docs/api.md대로 동작하는지 확인한다. 샵 요청은 가짜 수집기가 대신한다."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from figurevault.app import create_app
from figurevault.config import Settings
from figurevault.db import create_db_engine, make_session_factory, utcnow
from figurevault.errors import (
    AppError,
    CollectionHalted,
    DailyLimitReached,
    FetchFailed,
    ParseFailed,
    ProductNotFound,
    SearchParseFailed,
    ShopRefused,
)
from figurevault.models import FetchLog, Item, ItemStatus, PriceSnapshot, Purchase
from figurevault.services.page_parser import ProductInfo
from figurevault.services.search_parser import SearchHit, SearchPage
from tests.pages import product_page, search_page, search_row

BASE_URL = "http://127.0.0.1:47800"
ORIGIN = {"Origin": BASE_URL}
SHOP_URL = "https://maniahouse.co.kr/product/detail.html?product_no={}"


class FakeFetcher:
    def __init__(self) -> None:
        self.calls: list[int] = []
        self.by_user: list[bool] = []
        self.searches: list[str] = []
        self.search_page = SearchPage(total=0, hits=[])
        self.error: Exception | None = None
        self.sold_out = False
        self.paused = False
        self.is_halted = False
        self.resumes = 0

    async def search_products(self, keyword: str) -> SearchPage:
        self.searches.append(keyword)
        if self.error is not None:
            raise self.error
        return self.search_page

    async def fetch_product(self, product_no: int, *, by_user: bool = False) -> ProductInfo:
        self.calls.append(product_no)
        self.by_user.append(by_user)
        if self.error is not None:
            raise self.error
        return ProductInfo(
            product_no=product_no,
            name=f"시험용 피규어 {product_no}",
            image_url="https://maniahouse.co.kr/web/product/big/sample.jpg",
            price=product_no * 10,
            sold_out=self.sold_out,
        )

    def requests_today(self) -> int:
        return len(self.calls) + len(self.searches)

    def paused_today(self) -> bool:
        return self.paused

    def halted(self) -> bool:
        return self.is_halted

    def resume(self) -> None:
        self.resumes += 1
        self.is_halted = False


@pytest.fixture
def fetcher() -> FakeFetcher:
    return FakeFetcher()


@pytest.fixture
def client(settings: Settings, fetcher: FakeFetcher) -> Iterator[TestClient]:
    app = create_app(settings, fetcher=fetcher)
    with TestClient(app, base_url=BASE_URL, raise_server_exceptions=False) as test_client:
        yield test_client


def register(client: TestClient, product_no: int) -> httpx.Response:
    return client.post("/api/items", json={"url": SHOP_URL.format(product_no)}, headers=ORIGIN)


@contextmanager
def db(settings: Settings) -> Iterator[Session]:
    """테스트가 저장된 값을 직접 읽고 고칠 때 쓴다."""
    engine = create_db_engine(settings.db_url)
    try:
        with make_session_factory(engine)() as session:
            yield session
    finally:
        engine.dispose()


def count(settings: Settings, model) -> int:
    with db(settings) as session:
        return session.scalar(select(func.count(model.id))) or 0


def add_price(settings: Settings, item_id: int, price: int, *, sold_out: bool = False) -> None:
    """등록 뒤의 수집을 흉내 내어 가격 기록을 하나 더한다."""
    with db(settings) as session:
        latest = session.scalar(select(func.max(PriceSnapshot.fetched_at)))
        fetched_at = latest.replace(tzinfo=UTC) + timedelta(days=1)
        session.add(
            PriceSnapshot(item_id=item_id, fetched_at=fetched_at, price=price, sold_out=sold_out)
        )
        session.commit()


def add_old_item(
    settings: Settings,
    product_no: int,
    history: list[tuple[float, int, bool]],
    *,
    status: ItemStatus = ItemStatus.WISHLIST,
    quantity: int = 1,
) -> int:
    """오래전에 등록해 수집해 온 상품을 흉내 낸다.

    `history`는 (며칠 전, 가격, 품절 여부)이고 오래된 것부터 적는다. 비우면 가격을 모르는
    상품이 된다.
    """
    now = utcnow()
    times = [now - timedelta(days=days_ago) for days_ago, _, _ in history]
    with db(settings) as session:
        item = Item(
            product_no=product_no,
            name=f"오래된 상품 {product_no}",
            status=status,
            tracking=True,
            quantity=quantity,
            last_fetch_success_at=times[-1] if times else None,
            last_fetch_attempt_at=times[-1] if times else None,
            consecutive_failures=0,
            created_at=times[0] if times else now,
        )
        session.add(item)
        session.flush()
        session.add_all(
            PriceSnapshot(item_id=item.id, fetched_at=fetched_at, price=price, sold_out=sold_out)
            for fetched_at, (_, price, sold_out) in zip(times, history, strict=True)
        )
        session.commit()
        return item.id


def settings_of(client: TestClient) -> Settings:
    return client.app.state.settings


def add_tracked_items(settings: Settings, how_many: int) -> None:
    engine = create_db_engine(settings.db_url)
    try:
        with make_session_factory(engine)() as session:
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
    finally:
        engine.dispose()


# --- 상태 확인, 수집 현황 ---


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"app": "FigureVault", "version": "0.2.0"}


def test_collector_status(client: TestClient, fetcher: FakeFetcher) -> None:
    register(client, 1001)
    fetcher.paused = True

    assert client.get("/api/collector").json() == {
        "requests_today": 1,
        "daily_limit": 100,
        "paused_today": True,
        "halted": False,
    }


# --- 통계 ---


def test_stats_of_an_empty_list(client: TestClient) -> None:
    response = client.get("/api/stats")

    assert response.status_code == 200
    assert response.json() == {
        "wanted": {
            "amount": 0,
            "change": 0,
            "wishlist": {"count": 0, "amount": 0},
            "reserved": {"count": 0, "amount": 0, "paid_amount": 0},
        },
        "owned": {"count": 0, "amount": 0, "this_year_amount": 0},
        "changed_items": [],
        "spending": [],
        "collection": {
            "tracked_count": 0,
            "tracked_limit": 50,
            "requests_today": 0,
            "daily_limit": 100,
            "paused_today": False,
            "halted": False,
            "stale_count": 0,
            "failed_count": 0,
            "last_fetched_at": None,
        },
    }


def test_stats_add_up_items_by_status(client: TestClient, fetcher: FakeFetcher) -> None:
    # 가짜 수집기는 가격을 상품 번호의 10배로 준다.
    ids = {no: register(client, no).json()["id"] for no in (1001, 1002, 1003, 1004)}
    patch(client, ids[1003], status="reserved")
    patch(client, ids[1004], status="owned")

    stats = client.get("/api/stats").json()

    assert stats["wanted"] == {
        "amount": 10010 + 10020 + 10030,
        "change": 0,
        "wishlist": {"count": 2, "amount": 10010 + 10020},
        "reserved": {"count": 1, "amount": 10030, "paid_amount": 0},
    }
    # 보유로 바꾼 상품은 살 것에서 빠지고 추적도 꺼진다.
    assert stats["owned"] == {"count": 1, "amount": 0, "this_year_amount": 0}
    assert stats["collection"]["tracked_count"] == 3
    assert stats["collection"]["requests_today"] == 4
    assert stats["collection"]["last_fetched_at"] is not None


def test_stats_count_sold_out_items_at_their_last_price(
    client: TestClient, fetcher: FakeFetcher
) -> None:
    fetcher.sold_out = True
    register(client, 1001)

    assert client.get("/api/stats").json()["wanted"]["amount"] == 10010


def test_stats_do_not_ask_the_shop(client: TestClient, fetcher: FakeFetcher) -> None:
    register(client, 1001)

    client.get("/api/stats")
    client.get("/api/stats")

    assert fetcher.calls == [1001]
    assert fetcher.searches == []


def test_stats_show_when_collecting_is_paused(client: TestClient, fetcher: FakeFetcher) -> None:
    fetcher.paused = True

    assert client.get("/api/stats").json()["collection"]["paused_today"] is True


# --- 등록과 목록 ---


def test_empty_list(client: TestClient) -> None:
    assert client.get("/api/items").json() == {
        "items": [],
        "tracked_count": 0,
        "tracked_limit": 50,
    }


def test_register_fills_name_price_and_stock(client: TestClient, fetcher: FakeFetcher) -> None:
    response = register(client, 26813)

    assert response.status_code == 201
    item = response.json()
    assert item["product_no"] == 26813
    assert item["name"] == "시험용 피규어 26813"
    assert item["image_url"] == "https://maniahouse.co.kr/web/product/big/sample.jpg"
    assert item["shop_url"] == "https://maniahouse.co.kr/product/detail.html?product_no=26813"
    assert item["status"] == "wishlist"
    assert item["tracking"] is True
    assert item["price"] == 268_130
    assert item["sold_out"] is False
    assert item["last_fetched_at"].endswith("Z")
    assert item["created_at"].endswith("Z")
    assert set(item) == {
        "id",
        "product_no",
        "name",
        "image_url",
        "shop_url",
        "status",
        "tracking",
        "price",
        "sold_out",
        "first_price",
        "first_sold_out",
        "week_ago_price",
        "week_ago_sold_out",
        "lowest_price",
        "data_status",
        "quantity",
        "paid_amount",
        "last_fetched_at",
        "created_at",
    }
    # 가격 기록이 하나뿐이라 등록 때, 7일 전, 최저가가 모두 지금 값이다.
    assert item["first_price"] == item["week_ago_price"] == item["lowest_price"] == 268_130
    assert item["first_sold_out"] is False
    assert item["week_ago_sold_out"] is False
    assert item["data_status"] == "ok"
    assert item["quantity"] == 1
    assert item["paid_amount"] == 0
    assert fetcher.calls == [26813]

    listing = client.get("/api/items").json()
    assert listing["items"] == [item]
    assert listing["tracked_count"] == 1


def test_register_accepts_named_product_address(client: TestClient, fetcher: FakeFetcher) -> None:
    response = client.post(
        "/api/items",
        json={"url": "https://maniahouse.co.kr/product/예약판매-이름/26408/category/45/display/1/"},
        headers=ORIGIN,
    )

    assert response.status_code == 201
    assert fetcher.calls == [26408]


def test_sold_out_product_registers_with_price(client: TestClient, fetcher: FakeFetcher) -> None:
    fetcher.sold_out = True

    item = register(client, 1001).json()

    assert item["sold_out"] is True
    assert item["price"] == 10_010


def test_newest_item_comes_first(client: TestClient) -> None:
    register(client, 1001)
    register(client, 1002)
    register(client, 1003)

    numbers = [item["product_no"] for item in client.get("/api/items").json()["items"]]
    assert numbers == [1003, 1002, 1001]


def test_duplicate_is_rejected_before_asking_the_shop(
    client: TestClient, fetcher: FakeFetcher
) -> None:
    register(client, 1001)

    response = client.post(
        "/api/items",
        json={"url": "https://maniahouse.co.kr/product/other-name/1001/"},
        headers=ORIGIN,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_item"
    assert fetcher.calls == [1001]


@pytest.mark.parametrize(
    "url",
    [
        "",
        "피규어",
        "https://example.com/product/detail.html?product_no=5",
        "http://maniahouse.co.kr/product/detail.html?product_no=5",
        "https://maniahouse.co.kr@127.0.0.1/product/detail.html?product_no=5",
        "https://maniahouse.co.kr/board/free/list.html",
    ],
)
def test_other_addresses_are_rejected_without_a_request(
    client: TestClient, fetcher: FakeFetcher, url: str
) -> None:
    response = client.post("/api/items", json={"url": url}, headers=ORIGIN)

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "invalid_url",
            "message": "매니아하우스 상품 주소가 아닙니다. 상품 페이지의 주소를 붙여 넣어 주세요.",
        }
    }
    assert fetcher.calls == []


def test_tracking_limit_is_checked_before_asking_the_shop(
    client: TestClient, fetcher: FakeFetcher, settings: Settings
) -> None:
    add_tracked_items(settings, 50)

    response = register(client, 1001)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "tracking_limit"
    assert fetcher.calls == []


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ProductNotFound(), 404, "product_not_found"),
        (DailyLimitReached(), 429, "daily_limit"),
        (ShopRefused(), 503, "shop_refused"),
        (FetchFailed("내부 설명"), 502, "fetch_failed"),
        (ParseFailed("내부 설명"), 502, "parse_failed"),
    ],
)
def test_fetch_errors_are_reported_and_nothing_is_saved(
    client: TestClient,
    fetcher: FakeFetcher,
    settings: Settings,
    error: AppError,
    status: int,
    code: str,
) -> None:
    fetcher.error = error

    response = register(client, 1001)

    assert response.status_code == status
    body = response.json()
    assert body["error"]["code"] == code
    assert "내부 설명" not in response.text
    assert count(settings, Item) == 0
    assert count(settings, PriceSnapshot) == 0


def test_unexpected_error_hides_details(client: TestClient, fetcher: FakeFetcher) -> None:
    fetcher.error = RuntimeError("C:\\secret\\path 에서 실패")

    response = register(client, 1001)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text
    assert "Traceback" not in response.text


@pytest.mark.parametrize(
    "body",
    [{}, {"url": None}, {"url": 5}, {"url": "x" * 10_001}, {"url": "a", "extra": 1}, [], "text"],
)
def test_register_validates_body(client: TestClient, fetcher: FakeFetcher, body) -> None:
    response = client.post("/api/items", json=body, headers=ORIGIN)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert fetcher.calls == []


def test_malformed_json_is_a_validation_error(client: TestClient) -> None:
    response = client.post(
        "/api/items",
        content=b"{not json",
        headers={**ORIGIN, "Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# --- 수정 ---


def patch(client: TestClient, item_id: int, **changes) -> httpx.Response:
    return client.patch(f"/api/items/{item_id}", json=changes, headers=ORIGIN)


def test_rename(client: TestClient) -> None:
    item = register(client, 1001).json()

    response = patch(client, item["id"], name="  새 이름  ")

    assert response.status_code == 200
    assert response.json()["name"] == "새 이름"
    assert response.json()["price"] == item["price"]
    assert client.get("/api/items").json()["items"][0]["name"] == "새 이름"


def test_owned_turns_tracking_off(client: TestClient) -> None:
    item = register(client, 1001).json()

    updated = patch(client, item["id"], status="owned").json()

    assert updated["status"] == "owned"
    assert updated["tracking"] is False
    assert client.get("/api/items").json()["tracked_count"] == 0


def test_owned_keeps_tracking_when_asked(client: TestClient) -> None:
    item = register(client, 1001).json()

    updated = patch(client, item["id"], status="owned", tracking=True).json()

    assert updated["status"] == "owned"
    assert updated["tracking"] is True


def test_tracking_can_be_turned_back_on(client: TestClient) -> None:
    item = register(client, 1001).json()
    patch(client, item["id"], status="owned")

    updated = patch(client, item["id"], tracking=True).json()

    assert updated == {**item, "status": "owned", "tracking": True}


def test_other_status_changes_keep_tracking(client: TestClient) -> None:
    item = register(client, 1001).json()

    updated = patch(client, item["id"], status="reserved").json()

    assert updated["status"] == "reserved"
    assert updated["tracking"] is True


def test_cannot_track_more_than_the_limit(client: TestClient, settings: Settings) -> None:
    item = register(client, 1001).json()
    patch(client, item["id"], tracking=False)
    add_tracked_items(settings, 50)

    response = patch(client, item["id"], tracking=True)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "tracking_limit"
    assert client.get("/api/items").json()["tracked_count"] == 50


def test_update_unknown_item(client: TestClient) -> None:
    response = patch(client, 999, name="이름")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "item_not_found"


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": "가" * 201},
        {"name": None},
        {"status": "sold"},
        {"status": None},
        {"tracking": "yes"},
        {"tracking": 1},
        {"tracking": None},
        {"price": 1},
        {"product_no": 5},
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": 100},
        {"quantity": "2"},
        {"quantity": 2.5},
        {"quantity": True},
        {"quantity": None},
        # 결제 기록은 이 요청으로 바꾸지 않는다.
        {"purchase_price": 330_000},
        {"purchase_date": "2026-11-03"},
        {"paid_amount": 330_000},
        {"purchases": [{"amount": 330_000, "date": "2026-11-03"}]},
        # 하나라도 틀리면 함께 보낸 다른 값도 저장하지 않는다.
        {"name": "새 이름", "quantity": 0},
        {"quantity": 2, "status": "sold"},
    ],
)
def test_update_validates_body(client: TestClient, changes: dict) -> None:
    item = register(client, 1001).json()

    response = patch(client, item["id"], **changes)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert client.get("/api/items").json()["items"] == [item]


@pytest.mark.parametrize("item_id", ["abc", "0", "-1", "99999999999999999999"])
def test_update_validates_id(client: TestClient, item_id: str) -> None:
    response = client.patch(f"/api/items/{item_id}", json={"name": "이름"}, headers=ORIGIN)

    assert response.status_code == 422


# --- 없는 주소 ---


def test_unknown_api_address(client: TestClient) -> None:
    response = client.get("/api/nothing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_deleting_every_item_at_once_is_not_offered(client: TestClient) -> None:
    register(client, 1001)

    response = client.delete("/api/items", headers=ORIGIN)

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert len(client.get("/api/items").json()["items"]) == 1


# --- 수량 ---


def test_quantity_starts_at_one_and_can_be_changed(client: TestClient) -> None:
    item = register(client, 1001).json()
    assert item["quantity"] == 1

    for quantity in (2, 99, 1):
        response = patch(client, item["id"], quantity=quantity)

        assert response.status_code == 200
        assert response.json() == {**item, "quantity": quantity}
        assert client.get("/api/items").json()["items"] == [response.json()]


def test_quantity_changes_along_with_other_values(client: TestClient) -> None:
    item = register(client, 1001).json()

    updated = patch(client, item["id"], status="owned", quantity=3).json()

    assert updated == {
        **item,
        "status": "owned",
        "tracking": False,
        "data_status": "untracked",
        "quantity": 3,
    }


# --- 결제 기록 ---

PAID_ON = "2026-10-02"


def pay(client: TestClient, item_id: int, amount: int, paid_on: str = PAID_ON) -> httpx.Response:
    return client.post(
        f"/api/items/{item_id}/purchases", json={"amount": amount, "date": paid_on}, headers=ORIGIN
    )


def unpay(client: TestClient, item_id: int, purchase_id: int) -> httpx.Response:
    return client.delete(f"/api/items/{item_id}/purchases/{purchase_id}", headers=ORIGIN)


def detail_of(client: TestClient, item_id: int) -> dict:
    return client.get(f"/api/items/{item_id}").json()


def payment(**changes) -> dict:
    return {"amount": 30_000, "date": PAID_ON, **changes}


def test_payment_is_added(client: TestClient) -> None:
    item = register(client, 1001).json()
    assert item["paid_amount"] == 0
    owned = patch(client, item["id"], status="owned").json()

    response = pay(client, item["id"], 330_000, "2026-11-03")

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"item", "purchases"}
    assert body["item"] == {**owned, "paid_amount": 330_000}
    [purchase] = body["purchases"]
    assert purchase == {"id": purchase["id"], "amount": 330_000, "date": "2026-11-03"}
    assert type(purchase["id"]) is int
    # 목록과 상세도 같은 값을 준다.
    assert client.get("/api/items").json()["items"] == [body["item"]]
    detail = detail_of(client, item["id"])
    assert detail["item"] == body["item"]
    assert detail["purchases"] == body["purchases"]


def test_payment_accepts_the_ends_of_its_ranges(client: TestClient) -> None:
    item = register(client, 1001).json()
    today = date.today().isoformat()

    # 0원(받은 것)과 오늘 날짜, 1억 원과 2000년 1월 1일도 받는다.
    assert pay(client, item["id"], 0, today).status_code == 201
    response = pay(client, item["id"], 100_000_000, "2000-01-01")

    assert response.status_code == 201
    body = response.json()
    assert [(entry["amount"], entry["date"]) for entry in body["purchases"]] == [
        (100_000_000, "2000-01-01"),
        (0, today),
    ]
    assert body["item"]["paid_amount"] == 100_000_000


def test_payment_is_removed(client: TestClient, settings: Settings) -> None:
    item = register(client, 1001).json()
    deposit = pay(client, item["id"], 30_000, "2026-10-02").json()["purchases"][0]
    added = pay(client, item["id"], 100_000, "2026-11-20").json()
    balance = added["purchases"][1]
    assert added["item"]["paid_amount"] == 130_000

    response = unpay(client, item["id"], deposit["id"])

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"item", "purchases"}
    assert body["purchases"] == [balance]
    assert body["item"] == {**added["item"], "paid_amount": 100_000}
    assert detail_of(client, item["id"])["purchases"] == [balance]
    assert count(settings, Purchase) == 1
    # 이미 지운 것을 다시 지울 수는 없다.
    assert unpay(client, item["id"], deposit["id"]).json()["error"]["code"] == "purchase_not_found"


def test_payments_come_in_the_order_they_were_paid(client: TestClient) -> None:
    item = register(client, 1001).json()
    # 적은 순서는 잔금, 예약금, 잔금과 같은 날 한 건 더, 그보다 앞선 해의 한 건이다.
    written = [
        (100_000, "2026-11-20"),
        (30_000, "2026-10-02"),
        (5_000, "2026-11-20"),
        (7_000, "2025-12-31"),
    ]
    for amount, paid_on in written:
        body = pay(client, item["id"], amount, paid_on).json()

    # 낸 날이 이른 것이 앞에 오고, 같은 날이면 먼저 적은 것이 앞이다.
    expected = [
        (7_000, "2025-12-31"),
        (30_000, "2026-10-02"),
        (100_000, "2026-11-20"),
        (5_000, "2026-11-20"),
    ]
    assert [(entry["amount"], entry["date"]) for entry in body["purchases"]] == expected
    assert detail_of(client, item["id"])["purchases"] == body["purchases"]
    assert body["item"]["paid_amount"] == 142_000
    assert len({entry["id"] for entry in body["purchases"]}) == 4


def test_payments_survive_status_changes(client: TestClient) -> None:
    item = register(client, 1001).json()

    # 상태와 상관없이 저장한다. 위시리스트 상품의 결제는 산 것에 더하지 않는다.
    response = pay(client, item["id"], 330_000, "2026-11-03")
    assert response.status_code == 201
    saved = response.json()["purchases"]
    assert client.get("/api/stats").json()["owned"]["amount"] == 0

    for status, counted in [("reserved", True), ("owned", True), ("wishlist", False)]:
        updated = patch(client, item["id"], status=status).json()

        assert updated["status"] == status
        assert updated["paid_amount"] == 330_000
        assert detail_of(client, item["id"])["purchases"] == saved
        stats = client.get("/api/stats").json()
        assert stats["owned"]["amount"] == (330_000 if counted else 0)
        assert [year["amount"] for year in stats["spending"]] == ([330_000] if counted else [])


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"amount": 30_000},
        {"date": PAID_ON},
        payment(amount=-1),
        payment(amount=100_000_001),
        payment(amount="30000"),
        payment(amount=30000.5),
        payment(amount=True),
        payment(amount=None),
        payment(date="2026-13-01"),
        payment(date="2026-02-30"),
        payment(date="20261002"),
        payment(date="2026-10-2"),
        payment(date="2026-10-02T00:00:00"),
        payment(date=20261002),
        payment(date=None),
        payment(date="1999-12-31"),
        payment(date=(date.today() + timedelta(days=2)).isoformat()),
        # 모르는 속성은 받지 않는다.
        payment(memo="예약금"),
        payment(id=5),
        payment(item_id=5),
        [],
        [payment()],
        "text",
    ],
)
def test_payment_validates_body(client: TestClient, settings: Settings, body) -> None:
    item = register(client, 1001).json()

    response = client.post(f"/api/items/{item['id']}/purchases", json=body, headers=ORIGIN)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert count(settings, Purchase) == 0
    assert client.get("/api/items").json()["items"] == [item]


@pytest.mark.parametrize("bad_id", ["abc", "0", "-1", "1.5", "99999999999"])
def test_payment_validates_ids(client: TestClient, bad_id: str) -> None:
    item = register(client, 1001).json()
    kept = pay(client, item["id"], 30_000).json()["purchases"][0]

    responses = [
        client.post(f"/api/items/{bad_id}/purchases", json=payment(), headers=ORIGIN),
        client.delete(f"/api/items/{bad_id}/purchases/{kept['id']}", headers=ORIGIN),
        client.delete(f"/api/items/{item['id']}/purchases/{bad_id}", headers=ORIGIN),
    ]

    for response in responses:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    assert detail_of(client, item["id"])["purchases"] == [kept]


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}])
def test_payments_from_another_origin_are_refused(client: TestClient, headers: dict) -> None:
    item = register(client, 1001).json()
    kept = pay(client, item["id"], 30_000).json()["purchases"][0]

    added = client.post(f"/api/items/{item['id']}/purchases", json=payment(), headers=headers)
    removed = client.delete(f"/api/items/{item['id']}/purchases/{kept['id']}", headers=headers)

    for response in (added, removed):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"
    assert detail_of(client, item["id"])["purchases"] == [kept]


def test_an_item_holds_fifty_payments(client: TestClient) -> None:
    item = register(client, 1001).json()
    other = register(client, 1002).json()
    for n in range(50):
        assert pay(client, item["id"], 1_000 + n).status_code == 201

    response = pay(client, item["id"], 1)

    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "purchase_limit",
            "message": "결제 기록은 상품마다 50건까지 적을 수 있습니다.",
        }
    }
    saved = detail_of(client, item["id"])["purchases"]
    assert [entry["amount"] for entry in saved] == [1_000 + n for n in range(50)]
    # 한도는 상품마다 따로 센다.
    assert pay(client, other["id"], 1).status_code == 201
    # 한 건을 지우면 다시 적을 수 있다.
    assert unpay(client, item["id"], saved[0]["id"]).status_code == 200
    assert pay(client, item["id"], 1).status_code == 201
    assert len(detail_of(client, item["id"])["purchases"]) == 50


def test_removing_a_payment_the_item_does_not_have(client: TestClient) -> None:
    item = register(client, 1001).json()
    other = register(client, 1002).json()
    mine = pay(client, item["id"], 10_000).json()["purchases"][0]
    others = pay(client, other["id"], 30_000).json()["purchases"][0]

    # 없는 결제 id와, 다른 상품의 결제 id.
    for purchase_id in (999, others["id"]):
        response = unpay(client, item["id"], purchase_id)

        assert response.status_code == 404
        assert response.json() == {
            "error": {
                "code": "purchase_not_found",
                "message": "결제 기록을 찾을 수 없습니다. 화면을 새로 고쳐 주세요.",
            }
        }
    assert detail_of(client, item["id"])["purchases"] == [mine]
    assert detail_of(client, other["id"])["purchases"] == [others]


def test_payments_of_an_unknown_item(client: TestClient, settings: Settings) -> None:
    item = register(client, 1001).json()
    kept = pay(client, item["id"], 30_000).json()["purchases"][0]

    # 없는 상품이면 결제 id가 있는 것이어도 상품을 찾을 수 없다고 답한다.
    for response in (pay(client, 999, 30_000), unpay(client, 999, kept["id"])):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "item_not_found"
    assert count(settings, Purchase) == 1


# --- 삭제 ---


def delete(client: TestClient, item_id: int) -> httpx.Response:
    return client.delete(f"/api/items/{item_id}", headers=ORIGIN)


def test_delete_removes_the_item_with_its_records(client: TestClient, settings: Settings) -> None:
    doomed = register(client, 1001).json()
    kept = register(client, 1002).json()
    for item in (doomed, kept):
        add_price(settings, item["id"], 9_000)
        pay(client, item["id"], 30_000)

    response = delete(client, doomed["id"])

    assert response.status_code == 204
    assert response.content == b""
    listing = client.get("/api/items").json()
    assert [item["product_no"] for item in listing["items"]] == [1002]
    assert listing["tracked_count"] == 1
    gone = client.get(f"/api/items/{doomed['id']}")
    assert gone.status_code == 404
    assert gone.json()["error"]["code"] == "item_not_found"
    # 가격 기록과 결제 기록의 행도 함께 지워진다. 다른 상품의 기록은 그대로다.
    with db(settings) as session:
        assert session.scalars(select(Item.id)).all() == [kept["id"]]
        assert session.scalars(select(PriceSnapshot.item_id)).all() == [kept["id"]] * 2
        assert session.scalars(select(Purchase.item_id)).all() == [kept["id"]]
    assert len(detail_of(client, kept["id"])["history"]) == 2


def test_deleted_item_leaves_the_totals(client: TestClient, settings: Settings) -> None:
    empty = client.get("/api/stats").json()
    item = register(client, 1001).json()
    add_price(settings, item["id"], 9_000, sold_out=True)
    patch(client, item["id"], status="reserved", quantity=3)
    pay(client, item["id"], 5_000)

    assert delete(client, item["id"]).status_code == 204

    stats = client.get("/api/stats").json()
    # 오늘 샵에 보낸 요청 수만 남는다.
    assert stats == {**empty, "collection": {**empty["collection"], "requests_today": 1}}


def test_delete_unknown_item(client: TestClient) -> None:
    item = register(client, 1001).json()

    response = delete(client, 999)

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "item_not_found",
            "message": "상품을 찾을 수 없습니다. 목록을 새로 고쳐 주세요.",
        }
    }
    assert len(client.get("/api/items").json()["items"]) == 1
    # 이미 지운 상품을 다시 지워도 같다.
    assert delete(client, item["id"]).status_code == 204
    assert delete(client, item["id"]).json()["error"]["code"] == "item_not_found"


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}])
def test_delete_from_another_origin_is_refused(
    client: TestClient, settings: Settings, headers: dict
) -> None:
    item = register(client, 1001).json()
    pay(client, item["id"], 30_000)

    response = client.delete(f"/api/items/{item['id']}", headers=headers)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert client.get("/api/items").json()["items"][0]["paid_amount"] == 30_000
    assert count(settings, PriceSnapshot) == 1


@pytest.mark.parametrize("item_id", ["abc", "0", "-1", "1.5", "99999999999999999999"])
def test_delete_validates_id(client: TestClient, item_id: str) -> None:
    register(client, 1001)

    response = client.delete(f"/api/items/{item_id}", headers=ORIGIN)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert len(client.get("/api/items").json()["items"]) == 1


def test_deleted_item_can_be_registered_again(
    client: TestClient, fetcher: FakeFetcher, settings: Settings
) -> None:
    item = register(client, 1001).json()
    add_price(settings, item["id"], 9_000, sold_out=True)
    patch(client, item["id"], name="내가 붙인 이름", status="reserved", quantity=3)
    pay(client, item["id"], 30_000)
    delete(client, item["id"])

    response = register(client, 1001)

    assert response.status_code == 201
    again = response.json()
    # 새로 등록한 상품이다. 앞의 이름, 상태, 수량, 기록을 물려받지 않는다.
    assert again["product_no"] == 1001
    assert again["name"] == "시험용 피규어 1001"
    assert (again["status"], again["tracking"], again["quantity"]) == ("wishlist", True, 1)
    assert again["paid_amount"] == 0
    assert again["price"] == again["first_price"] == again["lowest_price"] == 10_010
    assert again["sold_out"] is False
    detail = detail_of(client, again["id"])
    assert [entry["price"] for entry in detail["history"]] == [10_010]
    assert detail["purchases"] == []
    assert client.get("/api/items").json()["items"] == [again]
    assert fetcher.calls == [1001, 1001]


def test_delete_does_not_ask_the_shop(client: TestClient, fetcher: FakeFetcher) -> None:
    item = register(client, 1001).json()

    delete(client, item["id"])

    assert fetcher.calls == [1001]
    assert fetcher.searches == []
    assert client.get("/api/collector").json()["requests_today"] == 1


def test_delete_keeps_the_count_of_todays_requests(settings: Settings) -> None:
    """지운 상품을 등록하느라 보낸 요청도 오늘 보낸 요청이다. 요청 기록은 건드리지 않는다."""

    def shop(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=product_page(int(request.url.params["product_no"])))

    app = create_app(settings, transport=httpx.MockTransport(shop))
    with TestClient(app, base_url=BASE_URL) as client:
        item = register(client, 26813).json()
        before = client.get("/api/collector").json()
        response = delete(client, item["id"])
        after = client.get("/api/collector").json()

    assert response.status_code == 204
    assert before["requests_today"] == 1
    assert after == before
    assert count(settings, FetchLog) == 1
    assert count(settings, Item) == 0
    assert count(settings, PriceSnapshot) == 0


def test_delete_frees_a_tracking_place(
    client: TestClient, fetcher: FakeFetcher, settings: Settings
) -> None:
    add_tracked_items(settings, 49)
    item = register(client, 1001).json()
    assert register(client, 1002).json()["error"]["code"] == "tracking_limit"

    delete(client, item["id"])

    assert client.get("/api/items").json()["tracked_count"] == 49
    assert client.get("/api/stats").json()["collection"]["tracked_count"] == 49
    assert register(client, 1002).status_code == 201
    assert fetcher.calls == [1001, 1002]


# --- 통계: 수량과 결제 기록 ---


def test_stats_multiply_prices_by_quantity(client: TestClient, settings: Settings) -> None:
    # 가짜 수집기는 가격을 상품 번호의 10배로 준다.
    ids = {no: register(client, no).json()["id"] for no in (1001, 1002, 1003)}
    patch(client, ids[1001], quantity=3)
    patch(client, ids[1002], status="reserved", quantity=2)
    patch(client, ids[1003], status="owned", quantity=4)
    add_price(settings, ids[1001], 10_010 - 1_000)
    add_price(settings, ids[1002], 10_020 + 500)
    add_price(settings, ids[1003], 10_030 + 9_000)  # 이미 산 상품의 변동은 세지 않는다.

    stats = client.get("/api/stats").json()

    assert stats["wanted"] == {
        "amount": 9_010 * 3 + 10_520 * 2,
        "change": -1_000 * 3 + 500 * 2,
        "wishlist": {"count": 3, "amount": 9_010 * 3},
        "reserved": {"count": 2, "amount": 10_520 * 2, "paid_amount": 0},
    }
    assert stats["owned"] == {"count": 4, "amount": 0, "this_year_amount": 0}


def test_stats_take_what_a_reservation_has_paid_off_what_is_left(client: TestClient) -> None:
    ids = {no: register(client, no).json()["id"] for no in (1001, 1002, 1003)}
    patch(client, ids[1001], status="reserved", quantity=2)
    patch(client, ids[1002], status="reserved")
    # 예약금을 두 번에 나눠 냈다.
    pay(client, ids[1001], 5_000)
    pay(client, ids[1001], 3_000)
    # 위시리스트 상품에 적어 둔 결제는 살 것에서 빼지 않고 산 것에도 더하지 않는다.
    pay(client, ids[1003], 4_000)

    stats = client.get("/api/stats").json()

    left = 10_010 * 2 - 8_000
    assert stats["wanted"] == {
        "amount": left + 10_020 + 10_030,
        "change": 0,
        "wishlist": {"count": 1, "amount": 10_030},
        "reserved": {"count": 3, "amount": left + 10_020, "paid_amount": 8_000},
    }
    # 예약 상품이 낸 돈은 산 것에 들어간다. 보유 수량은 그대로 0이다.
    assert stats["owned"]["count"] == 0
    assert stats["owned"]["amount"] == 8_000


def test_reservation_paid_more_than_its_price_has_nothing_left(client: TestClient) -> None:
    ids = {no: register(client, no).json()["id"] for no in (1001, 1002)}
    patch(client, ids[1001], status="reserved", quantity=2)
    patch(client, ids[1002], status="reserved")
    # 가격 × 수량(20,020원)보다 5,000원을 더 냈다.
    pay(client, ids[1001], 10_010 * 2 + 5_000)

    stats = client.get("/api/stats").json()

    # 남은 금액은 상품마다 0보다 작아지지 않는다. 더 낸 돈이 다른 예약의 남은 금액을 깎지 않는다.
    assert stats["wanted"]["reserved"] == {
        "count": 3,
        "amount": 10_020,
        "paid_amount": 10_010 * 2 + 5_000,
    }
    assert stats["wanted"]["amount"] == 10_020
    assert stats["owned"]["amount"] == 10_010 * 2 + 5_000


def test_stats_count_items_without_a_price_by_quantity_only(
    client: TestClient, settings: Settings
) -> None:
    add_old_item(settings, 5001, [], quantity=3)
    reserved = add_old_item(settings, 5002, [], status=ItemStatus.RESERVED, quantity=2)
    pay(client, reserved, 1_000)

    stats = client.get("/api/stats").json()

    assert stats["wanted"] == {
        "amount": 0,
        "change": 0,
        "wishlist": {"count": 3, "amount": 0},
        "reserved": {"count": 2, "amount": 0, "paid_amount": 1_000},
    }
    assert stats["changed_items"] == []


def test_stats_add_up_what_was_paid(client: TestClient) -> None:
    """단계 3의 완료 기준을 잇는다: 예약과 보유 상품에 낸 돈이 통계에 합산된다."""
    this_year = date.today().year
    last_year = this_year - 1
    payments = {
        1001: [(189_000, f"{this_year}-01-01")],
        # 예약금과 잔금을 따로 냈다.
        1002: [(30_000, f"{last_year}-03-10"), (70_000, f"{last_year}-03-20")],
        1003: [(48_000, f"{last_year}-03-20")],
        1004: [(259_000, f"{last_year}-11-05")],
        1005: [],  # 결제를 적지 않음
    }
    for product_no, paid in payments.items():
        item = register(client, product_no).json()
        assert patch(client, item["id"], status="owned").status_code == 200
        for amount, paid_on in paid:
            assert pay(client, item["id"], amount, paid_on).status_code == 201
        if product_no == 1001:
            patch(client, item["id"], quantity=2)
    # 예약 상품이 낸 예약금도 산 것에 든다. 보유 수량에는 들지 않는다.
    reserved = register(client, 1006).json()
    patch(client, reserved["id"], status="reserved")
    pay(client, reserved["id"], 50_000, f"{this_year}-01-01")
    # 살 것으로 남겨 둔 상품. 결제를 적어 두어도 산 것에 들지 않는다.
    wanted = register(client, 1008).json()
    pay(client, wanted["id"], 999_000, f"{this_year}-01-01")

    stats = client.get("/api/stats").json()

    assert stats["owned"] == {
        "count": 6,
        "amount": 189_000 + 100_000 + 48_000 + 259_000 + 50_000,
        "this_year_amount": 189_000 + 50_000,
    }
    # 낸 날의 해와 달로 나눈다. 최근 해가 앞에 오고, 건수는 상품 수가 아니라 결제 건수다.
    assert stats["spending"] == [
        {
            "year": this_year,
            "amount": 239_000,
            "count": 2,
            "months": [239_000] + [0] * 11,
        },
        {
            "year": last_year,
            "amount": 407_000,
            "count": 4,
            "months": [0, 0, 148_000, 0, 0, 0, 0, 0, 0, 0, 259_000, 0],
        },
    ]
    assert stats["wanted"]["wishlist"]["count"] == 1
    # 예약금(50,000원)이 가격(10,060원)보다 많아 남은 금액은 0이다.
    assert stats["wanted"]["reserved"] == {"count": 1, "amount": 0, "paid_amount": 50_000}


# --- 가격 변동과 상세 조회 ---


def test_item_reports_first_and_lowest_price(client: TestClient, settings: Settings) -> None:
    item = register(client, 1001).json()
    add_price(settings, item["id"], 9_000)
    add_price(settings, item["id"], 9_500, sold_out=True)

    listed = client.get("/api/items").json()["items"][0]

    assert listed["price"] == 9_500
    assert listed["sold_out"] is True
    assert listed["first_price"] == 10_010
    assert listed["lowest_price"] == 9_000


def test_detail_returns_the_item_and_its_history(
    client: TestClient, fetcher: FakeFetcher, settings: Settings
) -> None:
    item = register(client, 1001).json()
    register(client, 1002)
    add_price(settings, item["id"], 9_000)
    add_price(settings, item["id"], 9_500, sold_out=True)

    response = client.get(f"/api/items/{item['id']}")

    assert response.status_code == 200
    detail = response.json()
    assert set(detail) == {"item", "history", "purchases"}
    assert detail["purchases"] == []
    assert detail["item"] == client.get("/api/items").json()["items"][1]
    # 오래된 기록이 앞에 온다. 다른 상품의 기록은 섞이지 않는다.
    assert [(entry["price"], entry["sold_out"]) for entry in detail["history"]] == [
        (10_010, False),
        (9_000, False),
        (9_500, True),
    ]
    times = [entry["fetched_at"] for entry in detail["history"]]
    assert times == sorted(times)
    assert all(time.endswith("Z") for time in times)
    # 저장된 값만 읽는다.
    assert fetcher.calls == [1001, 1002]


def test_detail_of_unknown_item(client: TestClient) -> None:
    response = client.get("/api/items/999")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "item_not_found"


@pytest.mark.parametrize("item_id", ["0", "-1", "abc", "1.5", "99999999999"])
def test_detail_validates_id(client: TestClient, item_id: str) -> None:
    response = client.get(f"/api/items/{item_id}")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_data_status_follows_the_collection_record(
    client: TestClient, fetcher: FakeFetcher, settings: Settings
) -> None:
    ids = [register(client, no).json()["id"] for no in (1001, 1002, 1003, 1004)]
    with db(settings) as session:
        # 36시간 넘게 수집하지 못한 상품, 3회 연속 실패한 상품.
        session.get(Item, ids[1]).last_fetch_success_at = utcnow() - timedelta(hours=37)
        session.get(Item, ids[2]).consecutive_failures = 3
        session.commit()
    patch(client, ids[3], tracking=False)

    def statuses() -> list[str]:
        items = client.get("/api/items").json()["items"]
        return [item["data_status"] for item in reversed(items)]

    assert statuses() == ["ok", "stale", "failed", "untracked"]
    # 수집이 중지되면 추적 중인 상품은 모두 중지로 보인다.
    fetcher.is_halted = True
    assert statuses() == ["halted", "halted", "halted", "untracked"]


def test_stats_list_items_whose_price_changed_or_sold_out(
    client: TestClient, settings: Settings
) -> None:
    ids = {no: register(client, no).json()["id"] for no in (1001, 1002, 1003, 1004, 1005)}
    add_price(settings, ids[1001], 10_010 + 3_000)  # 오름
    add_price(settings, ids[1002], 10_020 - 2_000)  # 내림
    add_price(settings, ids[1003], 10_030)  # 그대로
    add_price(settings, ids[1004], 10_040, sold_out=True)  # 가격은 그대로, 품절
    add_price(settings, ids[1005], 10_050 + 9_000)  # 올랐지만 이미 산 상품
    patch(client, ids[1005], status="owned")
    patch(client, ids[1002], status="reserved")
    with db(settings) as session:
        session.get(Item, ids[1001]).consecutive_failures = 3
        session.get(Item, ids[1003]).last_fetch_success_at = utcnow() - timedelta(days=3)
        session.commit()

    stats = client.get("/api/stats").json()

    assert stats["wanted"]["change"] == 3_000 - 2_000
    # 최근에 등록한 상품이 앞에 온다. 살 것이 아닌 상품과 그대로인 상품은 빠진다.
    assert [item["product_no"] for item in stats["changed_items"]] == [1004, 1002, 1001]
    assert stats["changed_items"][1] == client.get(f"/api/items/{ids[1002]}").json()["item"]
    assert stats["collection"]["failed_count"] == 1
    assert stats["collection"]["stale_count"] == 1


# --- 7일 전 비교 ---


def test_item_reports_the_values_from_seven_days_ago(
    client: TestClient, settings: Settings
) -> None:
    item_id = add_old_item(
        settings,
        5001,
        [(10, 100_000, False), (8, 90_000, True), (6, 80_000, False), (1, 85_000, False)],
    )

    item = client.get("/api/items").json()["items"][0]

    assert item["id"] == item_id
    assert (item["first_price"], item["first_sold_out"]) == (100_000, False)
    # 7일 전까지의 기록 가운데 마지막 것은 8일 전의 기록이다.
    assert (item["week_ago_price"], item["week_ago_sold_out"]) == (90_000, True)
    assert (item["price"], item["sold_out"]) == (85_000, False)
    assert item["lowest_price"] == 80_000
    assert detail_of(client, item_id)["item"] == item


def test_item_younger_than_seven_days_compares_with_its_first_value(
    client: TestClient, settings: Settings
) -> None:
    add_old_item(settings, 5001, [(6, 100_000, True), (3, 95_000, False), (1, 90_000, False)])

    item = client.get("/api/items").json()["items"][0]

    assert (item["first_price"], item["first_sold_out"]) == (100_000, True)
    assert (item["week_ago_price"], item["week_ago_sold_out"]) == (100_000, True)
    assert (item["price"], item["sold_out"]) == (90_000, False)


def test_item_without_a_price_record_has_nothing_to_compare(
    client: TestClient, settings: Settings
) -> None:
    add_old_item(settings, 5001, [])

    item = client.get("/api/items").json()["items"][0]

    for name in ("price", "sold_out", "first_price", "first_sold_out", "lowest_price"):
        assert item[name] is None
    assert (item["week_ago_price"], item["week_ago_sold_out"]) == (None, None)
    assert (item["quantity"], item["paid_amount"]) == (1, 0)


def reasons_to_list(item: dict) -> set[str]:
    """`changed_items`에 드는 다섯 조건(docs/api.md 3.3) 가운데 이 상품에 맞는 것."""
    conditions = {
        "price differs from the first": item["price"] != item["first_price"],
        "sold out now": item["sold_out"],
        "restocked since the first": item["first_sold_out"] and not item["sold_out"],
        "price differs from a week ago": item["price"] != item["week_ago_price"],
        "stock differs from a week ago": item["sold_out"] != item["week_ago_sold_out"],
    }
    return {name for name, holds in conditions.items() if holds}


@pytest.mark.parametrize(
    ("history", "reasons"),
    [
        # 8일 전에 내린 뒤로 그대로다.
        pytest.param(
            [(10, 100_000, False), (8, 90_000, False), (1, 90_000, False)],
            {"price differs from the first"},
            id="price-differs-from-the-first",
        ),
        # 7일 전에도 지금도 품절이고 등록 때는 품절이 아니었다. 지금 품절이라 든다.
        pytest.param(
            [(10, 100_000, False), (8, 100_000, True), (1, 100_000, True)],
            {"sold out now"},
            id="sold-out-now-and-a-week-ago",
        ),
        # 등록 때 품절이었고 8일 전에 풀렸다.
        pytest.param(
            [(10, 100_000, True), (8, 100_000, False), (1, 100_000, False)],
            {"restocked since the first"},
            id="restocked-since-the-first",
        ),
        # 내렸다가 요 며칠 사이에 등록 때 가격으로 돌아왔다.
        pytest.param(
            [(10, 100_000, False), (8, 90_000, False), (1, 100_000, False)],
            {"price differs from a week ago"},
            id="price-differs-from-a-week-ago",
        ),
        # 7일 전에는 품절이었고 요 며칠 사이에 풀렸다. 등록 때는 품절이 아니었다.
        pytest.param(
            [(10, 100_000, False), (8, 100_000, True), (1, 100_000, False)],
            {"stock differs from a week ago"},
            id="stock-differs-from-a-week-ago",
        ),
        # 요 며칠 사이에 품절됐다.
        pytest.param(
            [(10, 100_000, False), (8, 100_000, False), (1, 100_000, True)],
            {"sold out now", "stock differs from a week ago"},
            id="sold-out-this-week",
        ),
        # 등록한 지 7일이 안 된 상품은 두 기준이 같은 값을 본다.
        pytest.param(
            [(3, 100_000, True), (1, 90_000, False)],
            {
                "price differs from the first",
                "restocked since the first",
                "price differs from a week ago",
                "stock differs from a week ago",
            },
            id="young-item-dropped-and-restocked",
        ),
        pytest.param(
            [(10, 100_000, False), (8, 100_000, False), (1, 100_000, False)],
            set(),
            id="nothing-changed",
        ),
        # 오르내리고 품절됐던 것이 7일 전에 이미 등록 때의 값으로 돌아와 있었다.
        pytest.param(
            [(20, 100_000, False), (15, 90_000, True), (8, 100_000, False), (1, 100_000, False)],
            set(),
            id="changed-and-came-back-over-a-week-ago",
        ),
        pytest.param([(3, 100_000, False)], set(), id="only-the-first-record"),
        pytest.param([], set(), id="no-price-record"),
    ],
)
@pytest.mark.parametrize("status", [ItemStatus.WISHLIST, ItemStatus.RESERVED])
def test_changed_items_follow_the_five_conditions(
    client: TestClient,
    settings: Settings,
    status: ItemStatus,
    history: list[tuple[float, int, bool]],
    reasons: set[str],
) -> None:
    item_id = add_old_item(settings, 5001, history, status=status)

    item = detail_of(client, item_id)["item"]
    changed = client.get("/api/stats").json()["changed_items"]

    assert reasons_to_list(item) == reasons
    assert changed == ([item] if reasons else [])


def test_changed_items_leave_out_what_was_bought(client: TestClient, settings: Settings) -> None:
    history = [(10, 100_000, True), (8, 90_000, False), (1, 80_000, True)]
    add_old_item(settings, 5001, history, status=ItemStatus.OWNED)
    add_old_item(settings, 5002, history, status=ItemStatus.RESERVED)
    add_old_item(settings, 5003, history)

    changed = client.get("/api/stats").json()["changed_items"]

    # 최근에 등록한 상품이 앞에 온다. 등록한 때가 같으면 나중에 넣은 것이 앞이다.
    assert [item["product_no"] for item in changed] == [5003, 5002]


def test_collector_reports_a_halt_and_resumes_it(client: TestClient, fetcher: FakeFetcher) -> None:
    fetcher.is_halted = True
    assert client.get("/api/collector").json()["halted"] is True
    assert client.get("/api/stats").json()["collection"]["halted"] is True

    # 다른 사이트가 사용자 대신 수집을 다시 켤 수 없다.
    assert client.post("/api/collector/resume").status_code == 403
    assert fetcher.resumes == 0

    response = client.post("/api/collector/resume", headers=ORIGIN)

    assert response.status_code == 200
    assert response.json() == {
        "requests_today": 0,
        "daily_limit": 100,
        "paused_today": False,
        "halted": False,
    }
    assert fetcher.resumes == 1
    assert client.get("/api/collector/resume").status_code == 405


def test_registration_is_refused_while_collection_is_halted(
    client: TestClient, fetcher: FakeFetcher
) -> None:
    fetcher.error = CollectionHalted()

    response = register(client, 1001)

    assert response.status_code == 503
    assert response.json()["error"] == {
        "code": "collection_halted",
        "message": (
            "샵이 3일 연속 요청을 거절해 수집을 중지했습니다. 통계 화면에서 다시 켤 수 있습니다."
        ),
    }
    assert count(settings_of(client), Item) == 0


# --- 실제 수집기를 끼운 등록 ---


def test_register_through_real_fetcher(settings: Settings) -> None:
    """주소 검증, 요청, 페이지 해석, 저장, 응답까지 한 번에 지나가는지 본다."""
    seen: list[httpx.Request] = []

    def shop(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text=product_page(26813, name="[예약판매] 시험", price=32_900))

    app = create_app(settings, transport=httpx.MockTransport(shop))
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.post(
            "/api/items",
            json={"url": "https://maniahouse.co.kr/product/이름/26813/?utm_source=x"},
            headers=ORIGIN,
        )
        collector = client.get("/api/collector").json()

    assert response.status_code == 201
    assert response.json()["name"] == "[예약판매] 시험"
    assert response.json()["price"] == 32_900
    assert [str(request.url) for request in seen] == [
        "https://maniahouse.co.kr/product/detail.html?product_no=26813"
    ]
    assert collector == {
        "requests_today": 1,
        "daily_limit": 100,
        "paused_today": False,
        "halted": False,
    }
    assert count(settings, FetchLog) == 1
    assert count(settings, PriceSnapshot) == 1


# --- 이름 검색 ---


def search(client: TestClient, keyword) -> httpx.Response:
    return client.post("/api/search", json={"keyword": keyword}, headers=ORIGIN)


def hit(product_no: int, **changes) -> SearchHit:
    values = {
        "product_no": product_no,
        "name": f"검색된 피규어 {product_no}",
        "image_url": "https://maniahouse.co.kr/web/product/medium/sample.jpg",
        "price": 50_000,
    }
    return SearchHit(**{**values, **changes})


def test_search_returns_shop_results(client: TestClient, fetcher: FakeFetcher) -> None:
    fetcher.search_page = SearchPage(
        total=2850, hits=[hit(2001), hit(2002, image_url=None, price=None)]
    )

    response = search(client, "  넨도로이드   미쿠 ")

    assert response.status_code == 200
    assert fetcher.searches == ["넨도로이드 미쿠"]
    assert response.json() == {
        "keyword": "넨도로이드 미쿠",
        "total": 2850,
        "results": [
            {
                "product_no": 2001,
                "name": "검색된 피규어 2001",
                "image_url": "https://maniahouse.co.kr/web/product/medium/sample.jpg",
                "price": 50_000,
                "shop_url": SHOP_URL.format(2001),
                "registered": False,
            },
            {
                "product_no": 2002,
                "name": "검색된 피규어 2002",
                "image_url": None,
                "price": None,
                "shop_url": SHOP_URL.format(2002),
                "registered": False,
            },
        ],
    }


def test_search_marks_registered_products(client: TestClient, fetcher: FakeFetcher) -> None:
    register(client, 2002)
    fetcher.search_page = SearchPage(total=2, hits=[hit(2001), hit(2002)])

    results = search(client, "미쿠").json()["results"]

    assert [(row["product_no"], row["registered"]) for row in results] == [
        (2001, False),
        (2002, True),
    ]


def test_search_result_registers_with_its_address(client: TestClient, fetcher: FakeFetcher) -> None:
    fetcher.search_page = SearchPage(total=1, hits=[hit(2001)])
    shop_url = search(client, "미쿠").json()["results"][0]["shop_url"]

    response = client.post("/api/items", json={"url": shop_url}, headers=ORIGIN)

    assert response.status_code == 201
    assert response.json()["product_no"] == 2001
    assert search(client, "미쿠").json()["results"][0]["registered"] is True


def test_search_saves_nothing(client: TestClient, fetcher: FakeFetcher, settings: Settings) -> None:
    fetcher.search_page = SearchPage(total=1, hits=[hit(2001)])

    search(client, "미쿠")

    assert count(settings, Item) == 0
    assert count(settings, PriceSnapshot) == 0


def test_search_without_results(client: TestClient) -> None:
    assert search(client, "없는 이름").json() == {"keyword": "없는 이름", "total": 0, "results": []}


def test_search_counts_as_a_request(client: TestClient) -> None:
    search(client, "미쿠")

    assert client.get("/api/collector").json()["requests_today"] == 1


def test_registration_is_marked_as_a_user_request(client: TestClient, fetcher: FakeFetcher) -> None:
    register(client, 1001)

    assert fetcher.by_user == [True]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (DailyLimitReached(), 429, "daily_limit"),
        (ShopRefused(), 503, "shop_refused"),
        (FetchFailed("내부 설명"), 502, "fetch_failed"),
        (SearchParseFailed("내부 설명"), 502, "search_parse_failed"),
    ],
)
def test_search_errors_are_reported(
    client: TestClient, fetcher: FakeFetcher, error: AppError, status: int, code: str
) -> None:
    fetcher.error = error

    response = search(client, "미쿠")

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "내부 설명" not in response.text


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"keyword": None},
        {"keyword": 5},
        {"keyword": ""},
        {"keyword": "   "},
        {"keyword": "가" * 51},
        {"keyword": "a\u0000b"},
        {"keyword": "미쿠", "page": 2},
        [],
        "text",
    ],
)
def test_search_validates_body(client: TestClient, fetcher: FakeFetcher, body) -> None:
    response = client.post("/api/search", json=body, headers=ORIGIN)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert fetcher.searches == []


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}])
def test_search_from_another_origin_is_refused(
    client: TestClient, fetcher: FakeFetcher, headers: dict
) -> None:
    response = client.post("/api/search", json={"keyword": "미쿠"}, headers=headers)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert fetcher.searches == []


def test_search_is_not_offered_as_a_plain_link(client: TestClient, fetcher: FakeFetcher) -> None:
    # 다른 사이트의 이미지 태그나 링크로는 샵 요청을 일으킬 수 없어야 한다.
    response = client.get("/api/search", params={"keyword": "미쿠"})

    assert response.status_code == 405
    assert fetcher.searches == []


def test_search_through_real_fetcher(settings: Settings) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/product/search.html"
        return httpx.Response(200, text=search_page([search_row(3001), search_row(3002)]))

    app = create_app(settings, transport=httpx.MockTransport(handle))
    with TestClient(app, base_url=BASE_URL) as test_client:
        body = search(test_client, "시험").json()

    assert [row["product_no"] for row in body["results"]] == [3001, 3002]
    assert body["total"] == 2
