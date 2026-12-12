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
    assert response.json() == {"app": "FigureVault", "version": "0.1.0"}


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
            "reserved": {"count": 0, "amount": 0},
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
        "reserved": {"count": 1, "amount": 10030},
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
        "lowest_price",
        "data_status",
        "purchase_price",
        "purchase_date",
        "last_fetched_at",
        "created_at",
    }
    assert item["first_price"] == item["lowest_price"] == 268_130
    assert item["data_status"] == "ok"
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
        {"purchase_price": -1},
        {"purchase_price": 100_000_001},
        {"purchase_price": "330000"},
        {"purchase_price": 330000.5},
        {"purchase_price": True},
        {"purchase_date": "2026-13-01"},
        {"purchase_date": "2026-02-30"},
        {"purchase_date": "20261103"},
        {"purchase_date": "2026-11-03T00:00:00"},
        {"purchase_date": 20261103},
        {"purchase_date": "1999-12-31"},
        {"purchase_date": (date.today() + timedelta(days=2)).isoformat()},
        # 하나라도 틀리면 함께 보낸 다른 값도 저장하지 않는다.
        {"name": "새 이름", "purchase_price": -1},
        {"purchase_price": 1000, "purchase_date": "1999-12-31"},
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


# --- 구매 기록과 지출 ---


def test_purchase_record_is_saved(client: TestClient) -> None:
    item = register(client, 1001).json()
    assert (item["purchase_price"], item["purchase_date"]) == (None, None)
    patch(client, item["id"], status="owned")

    response = patch(client, item["id"], purchase_price=330_000, purchase_date="2026-11-03")

    assert response.status_code == 200
    updated = response.json()
    assert updated["purchase_price"] == 330_000
    assert updated["purchase_date"] == "2026-11-03"
    assert updated["status"] == "owned"
    assert client.get("/api/items").json()["items"] == [updated]


def test_purchase_fields_can_be_sent_one_at_a_time(client: TestClient) -> None:
    item = register(client, 1001).json()

    patch(client, item["id"], purchase_price=0)
    updated = patch(client, item["id"], purchase_date=date.today().isoformat()).json()

    # 0원(받은 것)과 오늘 날짜도 받는다.
    assert updated["purchase_price"] == 0
    assert updated["purchase_date"] == date.today().isoformat()


def test_purchase_record_is_cleared_with_null(client: TestClient) -> None:
    item = register(client, 1001).json()
    patch(client, item["id"], purchase_price=330_000, purchase_date="2026-11-03")

    updated = patch(client, item["id"], purchase_price=None, purchase_date=None).json()

    assert (updated["purchase_price"], updated["purchase_date"]) == (None, None)


def test_purchase_record_survives_status_changes(client: TestClient) -> None:
    item = register(client, 1001).json()
    patch(client, item["id"], status="owned", purchase_price=330_000, purchase_date="2026-11-03")

    updated = patch(client, item["id"], status="wishlist").json()

    assert updated["purchase_price"] == 330_000
    assert updated["purchase_date"] == "2026-11-03"
    # 보유가 아닌 상품의 구매 기록은 산 것에 더하지 않는다.
    assert client.get("/api/stats").json()["owned"] == {
        "count": 0,
        "amount": 0,
        "this_year_amount": 0,
    }


def test_stats_add_up_what_was_bought(client: TestClient) -> None:
    """단계 3의 완료 기준: 보유로 바꾼 상품의 구매금액이 통계에 합산된다."""
    this_year = date.today().year
    last_year = this_year - 1
    purchases = {
        1001: (189_000, f"{this_year}-01-01"),
        1002: (100_000, f"{last_year}-03-10"),
        1003: (48_000, f"{last_year}-03-20"),
        1004: (259_000, f"{last_year}-11-05"),
        1005: (50_000, None),  # 구매일을 적지 않음
        1006: (None, f"{last_year}-06-01"),  # 구매금액을 적지 않음
        1007: (None, None),
    }
    for product_no, (price, bought_on) in purchases.items():
        item = register(client, product_no).json()
        changes: dict = {"status": "owned"}
        if price is not None:
            changes["purchase_price"] = price
        if bought_on is not None:
            changes["purchase_date"] = bought_on
        assert patch(client, item["id"], **changes).status_code == 200
    # 살 것으로 남겨 둔 상품. 구매 기록을 적어 두어도 산 것에 들지 않는다.
    wanted = register(client, 1008).json()
    patch(client, wanted["id"], purchase_price=999_000, purchase_date=f"{this_year}-01-01")

    stats = client.get("/api/stats").json()

    assert stats["owned"] == {
        "count": 7,
        "amount": 189_000 + 100_000 + 48_000 + 259_000 + 50_000,
        "this_year_amount": 189_000,
    }
    # 금액과 날짜를 모두 적은 것만 해와 달로 나눈다. 최근 해가 앞에 온다.
    assert stats["spending"] == [
        {
            "year": this_year,
            "amount": 189_000,
            "count": 1,
            "months": [189_000] + [0] * 11,
        },
        {
            "year": last_year,
            "amount": 407_000,
            "count": 3,
            "months": [0, 0, 148_000, 0, 0, 0, 0, 0, 0, 0, 259_000, 0],
        },
    ]
    assert stats["wanted"]["wishlist"]["count"] == 1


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
    assert set(detail) == {"item", "history"}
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
