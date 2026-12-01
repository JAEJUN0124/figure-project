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
    SearchParseFailed,
    ShopRefused,
)
from figurevault.models import FetchLog, Item, ItemStatus, PriceSnapshot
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


# --- 통계 ---


def test_stats_of_an_empty_list(client: TestClient) -> None:
    response = client.get("/api/stats")

    assert response.status_code == 200
    assert response.json() == {
        "wanted": {
            "amount": 0,
            "wishlist": {"count": 0, "amount": 0},
            "reserved": {"count": 0, "amount": 0},
        },
        "owned": {"count": 0},
        "collection": {
            "tracked_count": 0,
            "tracked_limit": 50,
            "requests_today": 0,
            "daily_limit": 100,
            "paused_today": False,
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
        "wishlist": {"count": 2, "amount": 10010 + 10020},
        "reserved": {"count": 1, "amount": 10030},
    }
    # 보유로 바꾼 상품은 살 것에서 빠지고 추적도 꺼진다.
    assert stats["owned"] == {"count": 1}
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
