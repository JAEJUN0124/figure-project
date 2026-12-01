"""API가 docs/api.md대로 동작하는지 확인한다. 샵 요청은 가짜 수집기가 대신한다."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from figurevault.app import create_app
from figurevault.config import Settings
from figurevault.db import create_db_engine, make_session_factory
from figurevault.errors import (
    AppError,
    DailyLimitReached,
    FetchFailed,
    ParseFailed,
    ProductNotFound,
    ShopRefused,
)
from figurevault.models import FetchLog, Item, ItemStatus, PriceSnapshot
from figurevault.services.page_parser import ProductInfo
from tests.pages import product_page

BASE_URL = "http://127.0.0.1:47800"
ORIGIN = {"Origin": BASE_URL}
SHOP_URL = "https://maniahouse.co.kr/product/detail.html?product_no={}"


class FakeFetcher:
    def __init__(self) -> None:
        self.calls: list[int] = []
        self.error: Exception | None = None
        self.sold_out = False
        self.paused = False

    async def fetch_product(self, product_no: int) -> ProductInfo:
        self.calls.append(product_no)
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
        return len(self.calls)

    def paused_today(self) -> bool:
        return self.paused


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


def count(settings: Settings, model) -> int:
    engine = create_db_engine(settings.db_url)
    try:
        with make_session_factory(engine)() as session:
            return session.scalar(select(func.count(model.id))) or 0
    finally:
        engine.dispose()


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
    assert response.json() == {"app": "FigureVault", "version": "0.1.0"}


def test_collector_status(client: TestClient, fetcher: FakeFetcher) -> None:
    register(client, 1001)
    fetcher.paused = True

    assert client.get("/api/collector").json() == {
        "requests_today": 1,
        "daily_limit": 100,
        "paused_today": True,
    }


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
        "last_fetched_at",
        "created_at",
    }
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


def test_delete_is_not_offered(client: TestClient) -> None:
    item = register(client, 1001).json()

    response = client.delete(f"/api/items/{item['id']}", headers=ORIGIN)

    assert response.status_code == 405
    assert len(client.get("/api/items").json()["items"]) == 1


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
    assert collector == {"requests_today": 1, "daily_limit": 100, "paused_today": False}
    assert count(settings, FetchLog) == 1
    assert count(settings, PriceSnapshot) == 1
