"""백업과 되돌리기(docs/api.md 6장, 기획서 F-06)를 확인한다. 샵 요청은 가짜 수집기가 대신한다."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from figurevault.app import create_app
from figurevault.config import Settings
from figurevault.db import utcnow
from figurevault.errors import InvalidBackup
from figurevault.models import AppState, FetchLog, Item, ItemStatus, PriceSnapshot, Purchase
from figurevault.models.backup import Backup
from figurevault.models.collection import CollectionRun, PriceCollection
from figurevault.models.preferences import NOTIFY_KEY
from figurevault.services.fetcher import RESUMED_AT_KEY
from tests.conftest import FakeClock, Shop, make_fetcher
from tests.test_api import BASE_URL, ORIGIN, FakeFetcher, db, register

KST = timezone(timedelta(hours=9))
IMAGE = "https://maniahouse.co.kr/web/product/big/202611/example.jpg"
TIME_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", re.ASCII)

DOCUMENT_KEYS = ["app", "format", "version", "exported_at", "items"]
ITEM_KEYS = [
    "product_no",
    "name",
    "image_url",
    "status",
    "tracking",
    "quantity",
    "created_at",
    "last_fetched_at",
    "last_attempt_at",
    "consecutive_failures",
    "prices",
    "purchases",
]
PRICE_KEYS = ["fetched_at", "price", "sold_out"]
PURCHASE_KEYS = ["amount", "date"]


def error(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


# docs/api.md 7장의 문구 그대로다.
INVALID_BACKUP = error(
    "invalid_backup",
    "백업 파일을 읽지 못했습니다. FigureVault에서 받은 백업 파일인지 확인해 주세요.",
)
BACKUP_TOO_NEW = error(
    "backup_too_new",
    "더 새 버전의 FigureVault에서 받은 백업 파일입니다. "
    "프로그램을 새 버전으로 바꾼 뒤 다시 시도해 주세요.",
)
BACKUP_TOO_LARGE = error("backup_too_large", "백업 파일이 너무 큽니다.")
FORBIDDEN = error("forbidden", "허용되지 않은 요청입니다.")


# --- 도구 ---


@pytest.fixture
def fetcher() -> FakeFetcher:
    return FakeFetcher()


@contextmanager
def running(settings: Settings, fetcher: FakeFetcher | None = None) -> Iterator[TestClient]:
    app = create_app(settings, fetcher=fetcher or FakeFetcher())
    with TestClient(app, base_url=BASE_URL, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def client(settings: Settings, fetcher: FakeFetcher) -> Iterator[TestClient]:
    with running(settings, fetcher) as test_client:
        yield test_client


def backup_item(product_no: int = 26813, **changes) -> dict:
    """docs/api.md 6.1의 예와 같은 상품 하나. 넘긴 속성만 바꾼다."""
    item = {
        "product_no": product_no,
        "name": "[예약판매] 상품명",
        "image_url": IMAGE,
        "status": "reserved",
        "tracking": True,
        "quantity": 1,
        "created_at": "2026-11-29T11:20:00Z",
        "last_fetched_at": "2026-12-14T04:00:12Z",
        "last_attempt_at": "2026-12-14T04:00:10Z",
        "consecutive_failures": 0,
        "prices": [{"fetched_at": "2026-11-29T11:20:00Z", "price": 34900, "sold_out": False}],
        "purchases": [{"amount": 30000, "date": "2026-10-02"}],
    }
    item.update(changes)
    return item


def backup_document(items: list | None = None, **changes) -> dict:
    """검증을 지나가는 백업 문서. `items`를 안 넘기면 상품 하나가 든다."""
    document = {
        "app": "FigureVault",
        "format": 1,
        "version": "0.2.0",
        "exported_at": "2026-12-14T09:00:00Z",
        "items": [backup_item()] if items is None else items,
    }
    document.update(changes)
    return document


def post(client: TestClient, action: str, document: object, **headers: str) -> httpx.Response:
    """`action`은 check 또는 restore. 문서는 파일에 적힌 것처럼 JSON 글자로 보낸다."""
    return client.post(
        f"/api/backup/{action}",
        content=json.dumps(document).encode(),
        headers={**ORIGIN, "Content-Type": "application/json", **headers},
    )


def everything(settings: Settings) -> dict[str, list[tuple]]:
    """DB에 든 것 전부. 무엇 하나라도 바뀌었는지 볼 때 쓴다."""
    tables = [model.__table__ for model in (Item, PriceSnapshot, Purchase, FetchLog, AppState)]
    with db(settings) as session:
        return {
            table.name: [
                tuple(row)
                for row in session.execute(select(table).order_by(*table.primary_key.columns))
            ]
            for table in tables
        }


def rows(settings: Settings, model) -> int:
    return len(everything(settings)[model.__tablename__])


def assert_refused(client: TestClient, settings: Settings, document: object) -> None:
    """확인과 되돌리기가 모두 invalid_backup으로 거절하고, DB는 하나도 바뀌지 않는다."""
    before = everything(settings)
    for action in ("check", "restore"):
        response = post(client, action, document)
        assert response.status_code == 422, action
        assert response.json() == INVALID_BACKUP, action
    assert everything(settings) == before


def add_item(
    settings: Settings,
    product_no: int,
    *,
    created_at: datetime,
    name: str | None = None,
    image_url: str | None = IMAGE,
    status: ItemStatus = ItemStatus.WISHLIST,
    tracking: bool = True,
    quantity: int = 1,
    prices: list[tuple[datetime, int, bool]] | None = None,
    payments: list[tuple[int, date]] | None = None,
    attempted_at: datetime | None = None,
    failures: int = 0,
) -> int:
    """수집해 온 상품을 DB에 바로 넣는다.

    `prices`는 (수집 시각, 판매가, 품절 여부), `payments`는 (낸 돈, 낸 날)이고 적은 순서대로
    들어간다. 마지막 수집 성공 시각은 가격 기록 가운데 가장 늦은 것이다.
    """
    prices = prices or []
    fetched_at = max((moment for moment, _, _ in prices), default=None)
    with db(settings) as session:
        item = Item(
            product_no=product_no,
            name=name or f"시험용 피규어 {product_no}",
            image_url=image_url,
            status=status,
            tracking=tracking,
            quantity=quantity,
            last_fetch_success_at=fetched_at,
            last_fetch_attempt_at=attempted_at or fetched_at,
            consecutive_failures=failures,
            created_at=created_at,
        )
        session.add(item)
        session.flush()
        for moment, price, sold_out in prices:
            session.add(
                PriceSnapshot(item_id=item.id, fetched_at=moment, price=price, sold_out=sold_out)
            )
            # 적은 순서대로 id가 붙게 한다.
            session.flush()
        for amount, paid_on in payments or []:
            session.add(
                Purchase(item_id=item.id, amount=amount, paid_on=paid_on, created_at=created_at)
            )
            session.flush()
        session.commit()
        return item.id


def add_local_records(settings: Settings) -> None:
    """백업에 넣지 않는 것: 샵에 보낸 요청 기록, 수집 중지를 푼 시각, 알림 설정."""
    with db(settings) as session:
        session.add_all(
            [
                FetchLog(
                    requested_at=datetime(2026, 12, 13, 4, 0, 10, tzinfo=UTC), status_code=200
                ),
                FetchLog(
                    requested_at=datetime(2026, 12, 14, 4, 0, 10, tzinfo=UTC), status_code=429
                ),
                FetchLog(requested_at=datetime(2026, 12, 14, 4, 0, 30, tzinfo=UTC)),
                AppState(key=RESUMED_AT_KEY, value="2026-12-10T01:02:03+00:00"),
                AppState(key=NOTIFY_KEY, value="0"),
            ]
        )
        session.commit()


def fill(settings: Settings) -> None:
    """되돌리기 전에 이미 있던 기록."""
    add_item(
        settings,
        555,
        name="먼저 있던 상품",
        status=ItemStatus.OWNED,
        tracking=False,
        created_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC),
        prices=[
            (datetime(2026, 10, 1, 9, 0, tzinfo=UTC), 88_000, False),
            (datetime(2026, 10, 2, 4, 0, 12, tzinfo=UTC), 87_000, True),
        ],
        payments=[(88_000, date(2026, 10, 1))],
    )
    add_local_records(settings)


@pytest.fixture(scope="module")
def shelf(tmp_path_factory) -> Iterator[tuple[TestClient, Settings]]:
    """기록이 들어 있는 도구 하나. 거절 사례들이 함께 쓴다.

    거절은 아무것도 바꾸지 않아야 하므로 같이 써도 된다. 사례마다 앞뒤의 DB를 견준다.
    """
    root = tmp_path_factory.mktemp("shelf")
    settings = Settings(data_dir=root / "data", static_dir=root / "static")
    with running(settings) as test_client:
        fill(settings)
        yield test_client, settings


def without_ids(value):
    if isinstance(value, dict):
        return {key: without_ids(inner) for key, inner in value.items() if key != "id"}
    if isinstance(value, list):
        return [without_ids(inner) for inner in value]
    return value


def shown(client: TestClient) -> dict:
    """화면이 읽는 것 전부: 목록, 상품마다의 상세, 통계. id는 뺀다. 순서는 그대로 둔다."""
    listing = client.get("/api/items").json()
    details = [client.get(f"/api/items/{item['id']}").json() for item in listing["items"]]
    stats = client.get("/api/stats").json()
    return without_ids({"list": listing, "details": details, "stats": stats})


# --- 왕복 ---


def test_backup_restores_into_another_copy_as_it_was(tmp_path: Path) -> None:
    old_pc = Settings(data_dir=tmp_path / "old" / "data", static_dir=tmp_path / "static")
    new_pc = Settings(data_dir=tmp_path / "new" / "data", static_dir=tmp_path / "static")
    now = utcnow()
    today = date.today()

    def ago(**how_long) -> datetime:
        return now - timedelta(**how_long)

    def days_ago(days: int) -> date:
        return today - timedelta(days=days)

    same_moment = ago(days=20)
    with running(old_pc) as old:
        # 값이 내려 온 위시리스트 상품.
        add_item(
            old_pc,
            1001,
            created_at=ago(days=30),
            prices=[
                (ago(days=30), 34_900, False),
                (ago(days=10), 33_900, False),
                (ago(hours=2), 32_900, False),
            ],
        )
        # 이미지가 없고 수량이 둘인 예약 상품. 품절이었다가 풀렸고, 두 해에 걸쳐 돈을 냈다.
        add_item(
            old_pc,
            1002,
            created_at=same_moment,
            image_url=None,
            status=ItemStatus.RESERVED,
            quantity=2,
            prices=[(same_moment, 120_000, True), (ago(days=1), 120_000, False)],
            payments=[(100_000, days_ago(3)), (30_000, days_ago(400))],
        )
        # 같은 순간에 등록한 보유 상품. 추적을 껐고, 같은 날 두 번 냈다.
        add_item(
            old_pc,
            1003,
            created_at=same_moment,
            status=ItemStatus.OWNED,
            tracking=False,
            quantity=3,
            prices=[(same_moment, 58_000, False)],
            payments=[(58_000, today), (59_000, today), (60_000, days_ago(40))],
        )
        # 수집이 세 번 연속 실패한 상품. 마지막 값은 품절이다.
        add_item(
            old_pc,
            1004,
            created_at=ago(days=15),
            failures=3,
            prices=[(ago(days=15), 77_000, False), (ago(days=5), 79_000, True)],
            attempted_at=ago(hours=3),
        )
        # 한 번도 수집하지 못해 가격을 모르는 상품.
        add_item(old_pc, 1005, created_at=ago(days=2), failures=1, attempted_at=ago(days=1))
        # 추적을 끈 위시리스트 상품. 결제 기록이 남아 있다.
        add_item(
            old_pc,
            1006,
            created_at=ago(days=1),
            tracking=False,
            prices=[(ago(days=1), 15_000, False)],
            payments=[(10_000, days_ago(1))],
        )

        before = shown(old)
        download = old.get("/api/backup")

        # 견줄 것이 고루 들어 있는지 먼저 본다.
        listed = before["list"]["items"]
        assert [item["product_no"] for item in listed] == [1006, 1005, 1004, 1003, 1002, 1001]
        assert {item["data_status"] for item in listed} == {"ok", "stale", "failed", "untracked"}
        assert before["stats"]["spending"] != []
        assert before["stats"]["changed_items"] != []

    assert download.status_code == 200
    counts = {
        "exported_at": download.json()["exported_at"],
        "items": 6,
        "prices": 9,
        "purchases": 6,
    }

    with running(new_pc) as new:
        assert new.get("/api/items").json()["items"] == []
        # 받은 파일의 내용 그대로 보낸다.
        restored = new.post("/api/backup/restore", content=download.content, headers=ORIGIN)

        assert restored.status_code == 200
        assert restored.json() == counts
        assert shown(new) == before

    # 받은 PC에 그대로 되돌려도 달라지는 것이 없다.
    with running(old_pc) as old:
        assert old.post("/api/backup/restore", content=download.content, headers=ORIGIN).json() == (
            counts
        )
        assert shown(old) == before


def test_restored_backup_downloads_as_the_same_file(client: TestClient) -> None:
    document = backup_document(
        items=[
            backup_item(1001, status="wishlist", purchases=[]),
            backup_item(
                1002,
                image_url=None,
                tracking=False,
                quantity=3,
                created_at="2026-11-30T00:00:00Z",
                last_fetched_at=None,
                last_attempt_at="2026-12-01T04:00:10Z",
                consecutive_failures=4,
                prices=[],
                purchases=[
                    {"amount": 1000, "date": "2026-10-02"},
                    {"amount": 2000, "date": "2026-10-02"},
                    {"amount": 500, "date": "2026-11-20"},
                ],
            ),
        ]
    )

    assert post(client, "restore", document).status_code == 200

    assert client.get("/api/backup").json()["items"] == document["items"]


# --- 받기 ---


def test_backup_downloads_as_a_file_named_after_today(client: TestClient) -> None:
    response = client.get("/api/backup")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    # 날짜는 PC의 현지 날짜다.
    assert response.headers["content-disposition"] == (
        f'attachment; filename="figurevault-backup-{date.today().isoformat()}.json"'
    )


def test_backup_file_is_named_after_the_local_date(session_factory, clock: FakeClock) -> None:
    # 11월 30일 16시(UTC)는 한국에서는 12월 1일 새벽 1시다.
    clock.advance(hours=13)

    assert Backup(session_factory, now=clock.now, local_tz=KST).today() == date(2026, 12, 1)
    assert Backup(session_factory, now=clock.now, local_tz=UTC).today() == date(2026, 11, 30)


def test_backup_of_an_empty_list(client: TestClient) -> None:
    before = utcnow().replace(microsecond=0)

    document = client.get("/api/backup").json()

    assert list(document) == DOCUMENT_KEYS
    exported_at = document.pop("exported_at")
    assert document == {"app": "FigureVault", "format": 1, "version": "0.2.0", "items": []}
    assert TIME_PATTERN.fullmatch(exported_at)
    exported = datetime.strptime(exported_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert before <= exported <= utcnow()


def test_backup_document_follows_the_api_definition(client: TestClient, settings: Settings) -> None:
    add_item(
        settings,
        26813,
        name="[예약판매] 상품명",
        status=ItemStatus.RESERVED,
        created_at=datetime(2026, 11, 29, 11, 20, 0, 999_000, tzinfo=UTC),
        prices=[
            (datetime(2026, 11, 29, 11, 20, 0, 999_000, tzinfo=UTC), 34_900, False),
            (datetime(2026, 12, 14, 4, 0, 12, 345_678, tzinfo=UTC), 32_900, True),
        ],
        payments=[(30_000, date(2026, 10, 2))],
        attempted_at=datetime(2026, 12, 14, 4, 0, 10, tzinfo=UTC),
    )

    document = client.get("/api/backup").json()

    assert list(document) == DOCUMENT_KEYS
    [item] = document["items"]
    assert list(item) == ITEM_KEYS
    assert [list(price) for price in item["prices"]] == [PRICE_KEYS, PRICE_KEYS]
    assert [list(purchase) for purchase in item["purchases"]] == [PURCHASE_KEYS]
    # 시각은 초까지만 적는다.
    assert item == {
        "product_no": 26813,
        "name": "[예약판매] 상품명",
        "image_url": IMAGE,
        "status": "reserved",
        "tracking": True,
        "quantity": 1,
        "created_at": "2026-11-29T11:20:00Z",
        "last_fetched_at": "2026-12-14T04:00:12Z",
        "last_attempt_at": "2026-12-14T04:00:10Z",
        "consecutive_failures": 0,
        "prices": [
            {"fetched_at": "2026-11-29T11:20:00Z", "price": 34900, "sold_out": False},
            {"fetched_at": "2026-12-14T04:00:12Z", "price": 32900, "sold_out": True},
        ],
        "purchases": [{"amount": 30000, "date": "2026-10-02"}],
    }


def test_backup_lists_items_and_records_oldest_first(
    client: TestClient, settings: Settings
) -> None:
    # 나중에 등록한 상품을 먼저 넣고, 가격 기록과 결제 기록도 뒤섞어 넣는다.
    add_item(
        settings,
        1002,
        created_at=datetime(2026, 11, 20, tzinfo=UTC),
        prices=[
            (datetime(2026, 11, 22, tzinfo=UTC), 300, False),
            (datetime(2026, 11, 20, tzinfo=UTC), 100, False),
            (datetime(2026, 11, 21, tzinfo=UTC), 200, False),
        ],
        payments=[
            (3, date(2026, 11, 5)),
            (1, date(2026, 10, 1)),
            (4, date(2026, 11, 5)),
            (2, date(2026, 10, 15)),
        ],
    )
    add_item(settings, 1001, created_at=datetime(2026, 11, 10, tzinfo=UTC))
    add_item(settings, 1003, created_at=datetime(2026, 11, 20, tzinfo=UTC))

    items = client.get("/api/backup").json()["items"]

    # 먼저 등록한 상품이 앞이고, 같은 때 등록했으면 먼저 넣은 것이 앞이다. 목록 조회와는 반대다.
    assert [item["product_no"] for item in items] == [1001, 1002, 1003]
    assert [price["price"] for price in items[1]["prices"]] == [100, 200, 300]
    # 낸 날이 이른 것이 앞이고, 같은 날이면 먼저 적은 것이 앞이다.
    assert [purchase["amount"] for purchase in items[1]["purchases"]] == [1, 2, 3, 4]
    assert items[0]["prices"] == []
    assert items[0]["purchases"] == []
    listed = client.get("/api/items").json()["items"]
    assert [item["product_no"] for item in listed] == [1003, 1002, 1001]


def test_backup_leaves_out_what_belongs_to_this_pc(
    client: TestClient, settings: Settings, fetcher: FakeFetcher
) -> None:
    register(client, 1001)
    add_local_records(settings)
    fetcher.is_halted = True
    asked = list(fetcher.calls)

    response = client.get("/api/backup")

    document = response.json()
    assert set(document) == set(DOCUMENT_KEYS)
    assert [set(item) for item in document["items"]] == [set(ITEM_KEYS)]
    # 샵에 보낸 요청 기록, 수집 중지를 푼 시각, 알림 설정은 어떤 모양으로도 들어 있지 않다.
    for local_value in (RESUMED_AT_KEY, NOTIFY_KEY, "2026-12-10T01:02:03", "fetch_log", "halted"):
        assert local_value not in response.text
    # 샵에는 요청을 보내지 않는다.
    assert fetcher.calls == asked


def test_backup_changes_nothing(client: TestClient, settings: Settings) -> None:
    fill(settings)
    before = everything(settings)

    assert client.get("/api/backup").status_code == 200

    assert everything(settings) == before


@pytest.mark.parametrize("fetch_site", ["cross-site", "same-site"])
def test_backup_is_not_handed_to_a_page_of_another_site(
    client: TestClient, settings: Settings, fetch_site: str
) -> None:
    fill(settings)

    response = client.get("/api/backup", headers={"Sec-Fetch-Site": fetch_site})

    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert "content-disposition" not in response.headers


@pytest.mark.parametrize("fetch_site", ["same-origin", "none", None])
def test_backup_is_handed_to_the_tool_itself(
    client: TestClient, settings: Settings, fetch_site: str | None
) -> None:
    fill(settings)
    # 주소창에 직접 친 요청은 none이고, 이 값을 보내지 않는 옛 브라우저도 있다.
    headers = {} if fetch_site is None else {"Sec-Fetch-Site": fetch_site}

    response = client.get("/api/backup", headers=headers)

    assert response.status_code == 200
    assert [item["product_no"] for item in response.json()["items"]] == [555]


def test_backup_is_not_handed_out_under_another_host_name(
    client: TestClient, settings: Settings
) -> None:
    fill(settings)

    response = client.get("/api/backup", headers={"Host": "figurevault.example:47800"})

    assert response.status_code == 403
    assert response.json() == FORBIDDEN


def test_backup_is_not_readable_from_another_origin(client: TestClient) -> None:
    # 다른 출처를 허용하는 응답 헤더를 붙이지 않는다 (기획서 9.2).
    response = client.get("/api/backup", headers={"Origin": "https://evil.example"})

    assert not [name for name in response.headers if name.startswith("access-control-")]
    assert response.headers["cache-control"] == "no-store"


# --- 확인 ---


def test_check_counts_what_the_file_holds_and_changes_nothing(
    client: TestClient, settings: Settings, fetcher: FakeFetcher
) -> None:
    fill(settings)
    before = everything(settings)
    document = backup_document(
        exported_at="2026-12-10T09:00:00Z",
        items=[
            backup_item(1001),
            backup_item(
                1002,
                prices=[
                    {"fetched_at": "2026-11-29T11:20:00Z", "price": 34900, "sold_out": False},
                    {"fetched_at": "2026-11-30T04:00:12Z", "price": 32900, "sold_out": True},
                ],
                purchases=[],
            ),
            backup_item(1003, prices=[], purchases=[{"amount": 1, "date": "2026-10-02"}] * 3),
        ],
    )

    response = post(client, "check", document)

    assert response.status_code == 200
    assert response.json() == {
        "exported_at": "2026-12-10T09:00:00Z",
        "items": 3,
        "prices": 3,
        "purchases": 4,
    }
    assert everything(settings) == before
    assert fetcher.calls == []


def test_check_of_an_empty_backup(client: TestClient) -> None:
    response = post(client, "check", backup_document(items=[]))

    assert response.status_code == 200
    assert response.json() == {
        "exported_at": "2026-12-14T09:00:00Z",
        "items": 0,
        "prices": 0,
        "purchases": 0,
    }


# --- 되돌리기 ---


def test_restore_replaces_every_item_and_record(
    client: TestClient, settings: Settings, fetcher: FakeFetcher
) -> None:
    register(client, 1001)
    register(client, 1002)
    old_id = client.get("/api/items").json()["items"][0]["id"]
    paid = client.post(
        f"/api/items/{old_id}/purchases",
        json={"amount": 12_345, "date": "2026-10-02"},
        headers=ORIGIN,
    )
    assert paid.status_code == 201
    asked = list(fetcher.calls)
    document = backup_document(
        items=[
            backup_item(26813),
            # 지금 있는 상품과 번호가 같아도 된다. 지금 것은 지워지기 때문이다.
            backup_item(
                1001,
                name="파일에 든 1001",
                status="wishlist",
                created_at="2026-11-30T00:00:00Z",
                prices=[
                    {"fetched_at": "2026-11-30T00:00:00Z", "price": 50_000, "sold_out": False},
                    {"fetched_at": "2026-12-01T04:00:12Z", "price": 48_000, "sold_out": False},
                ],
                purchases=[],
            ),
        ]
    )

    response = post(client, "restore", document)

    assert response.status_code == 200
    assert response.json() == {
        "exported_at": "2026-12-14T09:00:00Z",
        "items": 2,
        "prices": 3,
        "purchases": 1,
    }
    listing = client.get("/api/items").json()
    assert [(item["product_no"], item["name"]) for item in listing["items"]] == [
        (1001, "파일에 든 1001"),
        (26813, "[예약판매] 상품명"),
    ]
    assert listing["tracked_count"] == 2
    # 앞서 있던 가격 기록과 결제 기록은 하나도 남지 않는다.
    assert rows(settings, Item) == 2
    assert rows(settings, PriceSnapshot) == 3
    assert rows(settings, Purchase) == 1
    with db(settings) as session:
        assert session.scalars(select(Purchase.amount)).all() == [30_000]
        assert sorted(session.scalars(select(PriceSnapshot.price))) == [34_900, 48_000, 50_000]
    # 샵에는 요청을 보내지 않는다.
    assert fetcher.calls == asked

    detail = client.get(f"/api/items/{listing['items'][0]['id']}").json()
    assert detail["item"]["price"] == 48_000
    assert detail["item"]["first_price"] == 50_000
    assert detail["history"] == [
        {"fetched_at": "2026-11-30T00:00:00Z", "price": 50_000, "sold_out": False},
        {"fetched_at": "2026-12-01T04:00:12Z", "price": 48_000, "sold_out": False},
    ]
    assert detail["purchases"] == []


def test_restore_of_an_empty_backup_clears_the_list(client: TestClient, settings: Settings) -> None:
    fill(settings)

    response = post(client, "restore", backup_document(items=[]))

    assert response.status_code == 200
    assert client.get("/api/items").json()["items"] == []
    assert (rows(settings, Item), rows(settings, PriceSnapshot), rows(settings, Purchase)) == (
        0,
        0,
        0,
    )


def test_restore_keeps_what_belongs_to_this_pc(client: TestClient, settings: Settings) -> None:
    fill(settings)
    before = everything(settings)

    assert post(client, "restore", backup_document()).status_code == 200

    after = everything(settings)
    # 샵에 보낸 요청 기록, 수집 중지를 푼 시각, 알림 설정은 지금 PC의 것을 그대로 둔다.
    assert after["fetch_log"] == before["fetch_log"]
    assert len(after["fetch_log"]) == 3
    assert after["app_state"] == before["app_state"]
    assert {key for key, _ in after["app_state"]} == {RESUMED_AT_KEY, NOTIFY_KEY}
    assert after["items"] != before["items"]


def test_restored_item_cannot_be_registered_twice(client: TestClient, fetcher: FakeFetcher) -> None:
    post(client, "restore", backup_document(items=[backup_item(1001)]))

    response = register(client, 1001)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_item"
    assert fetcher.calls == []


@pytest.mark.parametrize("action", ["check", "restore"])
@pytest.mark.parametrize(
    "headers",
    [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": "http://127.0.0.1"}],
    ids=["no-origin", "other-site", "null", "other-port"],
)
def test_backup_files_from_another_origin_are_refused(
    shelf: tuple[TestClient, Settings], action: str, headers: dict
) -> None:
    client, settings = shelf
    before = everything(settings)

    response = client.post(
        f"/api/backup/{action}", content=json.dumps(backup_document()), headers=headers
    )

    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert everything(settings) == before


def test_restore_is_not_offered_as_a_plain_link(shelf: tuple[TestClient, Settings]) -> None:
    client, settings = shelf
    before = everything(settings)

    for action in ("check", "restore"):
        response = client.get(f"/api/backup/{action}")
        assert response.status_code in (404, 405)
        assert response.json()["error"]["code"] in ("not_found", "method_not_allowed")
    assert everything(settings) == before


# --- 검증: 받는 값의 끝 ---


def part(document: dict, where: str) -> dict:
    """문서에서 값을 바꿀 자리: 문서, 첫 상품, 그 상품의 첫 가격 기록, 첫 결제 기록."""
    if where == "document":
        return document
    item = document["items"][0]
    if where == "item":
        return item
    return {"price": item["prices"][0], "purchase": item["purchases"][0]}[where]


# 그 속성을 뺀다는 표시.
MISSING = object()


def changed(where: str, name: str, value: object) -> dict:
    """한 군데만 바꾼 백업 문서."""
    document = backup_document()
    target = part(document, where)
    if value is MISSING:
        del target[name]
    else:
        target[name] = value
    return document


def case_id(value: object) -> str:
    if value is MISSING:
        return "missing"
    if isinstance(value, str) and re.fullmatch(r"\w+", value, re.ASCII):
        return value
    return json.dumps(value)[:40]


WITHIN_THE_RULES = [
    ("document", "items", []),
    ("document", "version", "0.1.0"),
    ("item", "product_no", 1),
    ("item", "product_no", 2_147_483_647),
    ("item", "name", "가"),
    ("item", "name", "가" * 200),
    ("item", "image_url", None),
    ("item", "status", "wishlist"),
    ("item", "status", "reserved"),
    ("item", "status", "owned"),
    ("item", "tracking", False),
    ("item", "quantity", 1),
    ("item", "quantity", 99),
    ("item", "consecutive_failures", 0),
    ("item", "consecutive_failures", 1_000_000),
    ("item", "last_fetched_at", None),
    ("item", "last_attempt_at", None),
    ("item", "prices", []),
    ("item", "purchases", []),
    ("price", "price", 1),
    ("price", "price", 10_000_000),
    ("price", "sold_out", True),
    ("purchase", "amount", 0),
    ("purchase", "amount", 100_000_000),
    ("purchase", "date", "2000-01-01"),
]


@pytest.mark.parametrize(("where", "name", "value"), WITHIN_THE_RULES, ids=case_id)
def test_restore_takes_values_at_the_ends_of_their_ranges(
    client: TestClient, where: str, name: str, value: object
) -> None:
    document = changed(where, name, value)

    assert post(client, "check", document).status_code == 200
    assert post(client, "restore", document).status_code == 200

    # 넣은 값이 그대로 들어갔는지 다시 받아서 본다.
    assert client.get("/api/backup").json()["items"] == document["items"]


def test_restore_takes_payments_up_to_tomorrow(client: TestClient, settings: Settings) -> None:
    fill(settings)
    today = date.today()

    def paid(days_from_today: int) -> dict:
        return changed("purchase", "date", (today + timedelta(days=days_from_today)).isoformat())

    # 모레부터는 받지 않는다.
    assert_refused(client, settings, paid(2))
    assert_refused(client, settings, paid(3))

    # 시간대가 앞선 PC에서 오늘 적은 결제는 이 PC의 내일일 수 있다. 하루의 여유를 둔다.
    for days_from_today in (0, 1):
        document = paid(days_from_today)
        assert post(client, "check", document).status_code == 200
        assert post(client, "restore", document).status_code == 200
        assert client.get("/api/backup").json()["items"] == document["items"]


def test_tomorrow_is_counted_from_the_local_date(session_factory, clock: FakeClock) -> None:
    # 11월 30일 16시(UTC)는 한국에서는 12월 1일 새벽 1시다.
    clock.advance(hours=13)
    in_korea = Backup(session_factory, now=clock.now, local_tz=KST)
    in_london = Backup(session_factory, now=clock.now, local_tz=UTC)

    # 한국에서는 내일이 12월 2일이다.
    assert in_korea.check(changed("purchase", "date", "2026-12-02")).purchases == 1
    with pytest.raises(InvalidBackup):
        in_korea.check(changed("purchase", "date", "2026-12-03"))
    # 런던에서는 내일이 12월 1일이다.
    assert in_london.check(changed("purchase", "date", "2026-12-01")).purchases == 1
    with pytest.raises(InvalidBackup):
        in_london.check(changed("purchase", "date", "2026-12-02"))


def test_restore_takes_two_thousand_items_and_no_more(
    client: TestClient, settings: Settings
) -> None:
    def items(how_many: int) -> list[dict]:
        return [
            backup_item(number, tracking=False, prices=[], purchases=[])
            for number in range(1, how_many + 1)
        ]

    response = post(client, "restore", backup_document(items=items(2000)))

    assert response.status_code == 200
    assert response.json()["items"] == 2000
    assert rows(settings, Item) == 2000

    assert_refused(client, settings, backup_document(items=items(2001)))
    assert rows(settings, Item) == 2000


def test_restore_takes_five_thousand_prices_of_an_item_and_no_more(
    client: TestClient, settings: Settings
) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)

    def prices(how_many: int) -> list[dict]:
        return [
            {
                "fetched_at": (start + timedelta(minutes=n)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "price": 10_000 + n,
                "sold_out": False,
            }
            for n in range(how_many)
        ]

    response = post(client, "restore", changed("item", "prices", prices(5000)))

    assert response.status_code == 200
    assert response.json()["prices"] == 5000
    assert rows(settings, PriceSnapshot) == 5000
    [item] = client.get("/api/items").json()["items"]
    assert (item["first_price"], item["price"], item["lowest_price"]) == (10_000, 14_999, 10_000)

    assert_refused(client, settings, changed("item", "prices", prices(5001)))


def test_restore_takes_fifty_payments_of_an_item_and_no_more(
    client: TestClient, settings: Settings
) -> None:
    def payments(how_many: int) -> list[dict]:
        return [{"amount": 1000 + n, "date": "2026-10-02"} for n in range(how_many)]

    response = post(client, "restore", changed("item", "purchases", payments(50)))

    assert response.status_code == 200
    assert response.json()["purchases"] == 50
    assert rows(settings, Purchase) == 50

    assert_refused(client, settings, changed("item", "purchases", payments(51)))


def test_restore_takes_fifty_tracked_items_and_no_more(
    client: TestClient, settings: Settings
) -> None:
    def items(tracked: int) -> list[dict]:
        # 추적을 끈 상품은 한도에 들지 않는다.
        return [
            backup_item(number, tracking=number <= tracked, prices=[], purchases=[])
            for number in range(1, tracked + 11)
        ]

    response = post(client, "restore", backup_document(items=items(50)))

    assert response.status_code == 200
    listing = client.get("/api/items").json()
    assert (listing["tracked_count"], listing["tracked_limit"]) == (50, 50)
    assert len(listing["items"]) == 60

    assert_refused(client, settings, backup_document(items=items(51)))


def test_restore_trims_the_blanks_around_a_name(client: TestClient) -> None:
    # 앞뒤 공백을 뺀 길이로 센다.
    document = changed("item", "name", "  " + "가" * 200 + "\n")

    assert post(client, "restore", document).status_code == 200

    assert client.get("/api/items").json()["items"][0]["name"] == "가" * 200


@pytest.mark.parametrize(
    "image_url",
    [
        "http://maniahouse.co.kr/web/product/big/a.jpg",
        "https://example.com/a.jpg",
        "https://maniahouse.co.kr.example.com/a.jpg",
        "https://maniahouse.co.kr@example.com/a.jpg",
        "https://example.com/https://maniahouse.co.kr/a.jpg",
        "https://maniahouse.co.kr:8443/a.jpg",
        "//maniahouse.co.kr/a.jpg",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "C:\\Users\\someone\\a.jpg",
        'https://maniahouse.co.kr/a.jpg" onerror="alert(1)',
        "",
    ],
)
def test_image_from_elsewhere_is_dropped_but_the_item_is_kept(
    client: TestClient, image_url: str
) -> None:
    document = changed("item", "image_url", image_url)

    assert post(client, "check", document).status_code == 200
    response = post(client, "restore", document)

    # 거절하지 않고 이미지 없이 넣는다 (기획서 9.3).
    assert response.status_code == 200
    [item] = client.get("/api/items").json()["items"]
    assert item["product_no"] == 26813
    assert item["image_url"] is None
    assert client.get("/api/backup").json()["items"][0]["image_url"] is None


def test_prices_in_any_order_are_restored_by_their_time(client: TestClient) -> None:
    document = changed(
        "item",
        "prices",
        [
            {"fetched_at": "2026-12-01T04:00:12Z", "price": 30_000, "sold_out": False},
            {"fetched_at": "2026-11-29T11:20:00Z", "price": 10_000, "sold_out": True},
            {"fetched_at": "2026-11-30T04:00:12Z", "price": 20_000, "sold_out": False},
            # 같은 시각의 기록은 파일에 적힌 순서를 지킨다.
            {"fetched_at": "2026-12-01T04:00:12Z", "price": 40_000, "sold_out": False},
        ],
    )

    assert post(client, "restore", document).status_code == 200

    [item] = client.get("/api/items").json()["items"]
    # 등록 때 값은 가장 이른 기록, 지금 값은 가장 늦은 기록이다.
    assert (item["first_price"], item["first_sold_out"]) == (10_000, True)
    assert (item["price"], item["sold_out"]) == (40_000, False)
    assert item["lowest_price"] == 10_000
    history = client.get(f"/api/items/{item['id']}").json()["history"]
    assert [entry["price"] for entry in history] == [10_000, 20_000, 30_000, 40_000]
    exported = client.get("/api/backup").json()["items"][0]["prices"]
    assert [entry["price"] for entry in exported] == [10_000, 20_000, 30_000, 40_000]


# --- 검증: docs/api.md 6.3의 표 ---

NOT_A_DOCUMENT = [[], [backup_document()], "FigureVault", 1, 1.5, True, None, {}]


@pytest.mark.parametrize("document", NOT_A_DOCUMENT, ids=case_id)
def test_backup_must_be_an_object(shelf: tuple[TestClient, Settings], document: object) -> None:
    assert_refused(*shelf, document)


OUTSIDE_THE_RULES = [
    # 파일: app이 FigureVault, format이 1 이상의 정수.
    ("document", "app", "figurevault"),
    ("document", "app", "OtherTool"),
    ("document", "app", ""),
    ("document", "app", None),
    ("document", "app", 1),
    ("document", "format", 0),
    ("document", "format", -1),
    ("document", "format", "1"),
    ("document", "format", 1.5),
    ("document", "format", True),
    ("document", "format", None),
    ("document", "format", [1]),
    ("document", "exported_at", None),
    ("document", "items", None),
    ("document", "items", {}),
    ("document", "items", "[]"),
    ("document", "items", 0),
    ("document", "items", [None]),
    ("document", "items", [[]]),
    ("document", "items", [1]),
    ("document", "items", ["26813"]),
    # product_no: 1 이상 2,147,483,647 이하의 정수.
    ("item", "product_no", 0),
    ("item", "product_no", -1),
    ("item", "product_no", 2_147_483_648),
    ("item", "product_no", "26813"),
    ("item", "product_no", 26813.5),
    ("item", "product_no", True),
    ("item", "product_no", None),
    # name: 앞뒤 공백을 뺀 1~200자.
    ("item", "name", ""),
    ("item", "name", "   "),
    ("item", "name", "\n\t"),
    ("item", "name", "가" * 201),
    ("item", "name", 123),
    ("item", "name", None),
    ("item", "name", ["상품명"]),
    # image_url: 문자열 또는 null.
    ("item", "image_url", 123),
    ("item", "image_url", False),
    ("item", "image_url", [IMAGE]),
    ("item", "image_url", {"url": IMAGE}),
    # status: wishlist, reserved, owned 중 하나.
    ("item", "status", "sold"),
    ("item", "status", "WISHLIST"),
    ("item", "status", " wishlist"),
    ("item", "status", ""),
    ("item", "status", None),
    ("item", "status", 1),
    ("item", "status", ["wishlist"]),
    # tracking: 불리언.
    ("item", "tracking", 0),
    ("item", "tracking", 1),
    ("item", "tracking", "true"),
    ("item", "tracking", None),
    # quantity: 1 이상 99 이하의 정수.
    ("item", "quantity", 0),
    ("item", "quantity", 100),
    ("item", "quantity", -1),
    ("item", "quantity", "1"),
    ("item", "quantity", 1.5),
    ("item", "quantity", True),
    ("item", "quantity", None),
    # consecutive_failures: 0 이상 1,000,000 이하의 정수.
    ("item", "consecutive_failures", -1),
    ("item", "consecutive_failures", 1_000_001),
    ("item", "consecutive_failures", "0"),
    ("item", "consecutive_failures", 0.5),
    ("item", "consecutive_failures", False),
    ("item", "consecutive_failures", None),
    # 시각: created_at은 꼭 있어야 한다.
    ("item", "created_at", None),
    # prices: price는 1 이상 1,000만 이하의 정수, sold_out은 불리언.
    ("item", "prices", None),
    ("item", "prices", {}),
    ("item", "prices", "[]"),
    ("item", "prices", [None]),
    ("item", "prices", [[]]),
    ("item", "prices", [34900]),
    ("price", "price", 0),
    ("price", "price", -1),
    ("price", "price", 10_000_001),
    ("price", "price", "34900"),
    ("price", "price", 34900.5),
    ("price", "price", True),
    ("price", "price", None),
    ("price", "sold_out", 0),
    ("price", "sold_out", 1),
    ("price", "sold_out", "false"),
    ("price", "sold_out", None),
    ("price", "fetched_at", None),
    # purchases: amount는 0 이상 1억 이하의 정수, date는 2000-01-01부터 오늘까지.
    ("item", "purchases", None),
    ("item", "purchases", {}),
    ("item", "purchases", [None]),
    ("item", "purchases", [30000]),
    ("purchase", "amount", -1),
    ("purchase", "amount", 100_000_001),
    ("purchase", "amount", "30000"),
    ("purchase", "amount", 30000.5),
    ("purchase", "amount", True),
    ("purchase", "amount", None),
    ("purchase", "date", "1999-12-31"),
    ("purchase", "date", "9999-12-31"),
    ("purchase", "date", "2026-13-01"),
    ("purchase", "date", "2026-02-30"),
    ("purchase", "date", "20261002"),
    ("purchase", "date", "2026-10-2"),
    ("purchase", "date", "2026/10/02"),
    ("purchase", "date", "2026-10-02T00:00:00Z"),
    ("purchase", "date", " 2026-10-02"),
    ("purchase", "date", ""),
    ("purchase", "date", 20261002),
    ("purchase", "date", None),
    # 모르는 속성이 더 들어 있으면 거절한다.
    ("document", "fetch_log", []),
    ("document", "settings", {"notify": False}),
    ("item", "id", 1),
    ("item", "shop_url", "https://maniahouse.co.kr/product/detail.html?product_no=26813"),
    ("price", "id", 1),
    ("purchase", "id", 3),
    ("purchase", "note", "예약금"),
    # 빠진 속성.
    *[("document", name, MISSING) for name in DOCUMENT_KEYS],
    *[("item", name, MISSING) for name in ITEM_KEYS],
    *[("price", name, MISSING) for name in PRICE_KEYS],
    *[("purchase", name, MISSING) for name in PURCHASE_KEYS],
]


@pytest.mark.parametrize(("where", "name", "value"), OUTSIDE_THE_RULES, ids=case_id)
def test_backup_with_a_value_outside_the_rules_is_refused(
    shelf: tuple[TestClient, Settings], where: str, name: str, value: object
) -> None:
    assert_refused(*shelf, changed(where, name, value))


TIME_PLACES = [
    ("document", "exported_at"),
    ("item", "created_at"),
    ("item", "last_fetched_at"),
    ("item", "last_attempt_at"),
    ("price", "fetched_at"),
]
# `2026-11-30T04:00:12Z` 형식이 아닌 것.
NOT_A_TIME = [
    "2026-11-30T04:00:12",
    "2026-11-30T04:00:12+00:00",
    "2026-11-30T13:00:12+09:00",
    "2026-11-30T04:00:12.000Z",
    "2026-11-30 04:00:12Z",
    "2026-11-30T04:00Z",
    "2026-11-30",
    "2026-11-30T04:00:12z",
    "2026-11-30t04:00:12Z",
    " 2026-11-30T04:00:12Z",
    "2026-11-30T04:00:12Z\n",
    # 없는 날과 없는 시각.
    "2026-13-01T00:00:00Z",
    "2026-02-30T00:00:00Z",
    "2026-11-30T24:00:00Z",
    "2026-11-30T04:60:00Z",
    "0000-01-01T00:00:00Z",
    "",
    1764475212,
    True,
    ["2026-11-30T04:00:12Z"],
]


@pytest.mark.parametrize(("where", "name"), TIME_PLACES)
@pytest.mark.parametrize("value", NOT_A_TIME, ids=case_id)
def test_backup_with_a_malformed_time_is_refused(
    shelf: tuple[TestClient, Settings], where: str, name: str, value: object
) -> None:
    assert_refused(*shelf, changed(where, name, value))


def test_times_must_be_written_in_plain_digits(shelf: tuple[TestClient, Settings]) -> None:
    # 전각 숫자. 숫자로 읽히기는 해도 `2026-11-30T04:00:12Z` 형식은 아니다.
    for where, name in TIME_PLACES:
        assert_refused(*shelf, changed(where, name, "２０２６-11-30T04:00:12Z"))


def test_payment_dates_must_be_written_in_plain_digits(shelf: tuple[TestClient, Settings]) -> None:
    assert_refused(*shelf, changed("purchase", "date", "２０２６-10-02"))


def test_backup_with_the_same_product_twice_is_refused(shelf: tuple[TestClient, Settings]) -> None:
    twice = [backup_item(1001), backup_item(1002), backup_item(1001, name="같은 번호")]

    assert_refused(*shelf, backup_document(items=twice))


def test_one_bad_item_among_good_ones_refuses_the_whole_file(
    shelf: tuple[TestClient, Settings],
) -> None:
    items = [backup_item(number) for number in range(1, 21)]
    items[-1]["purchases"][0]["amount"] = -1

    assert_refused(*shelf, backup_document(items=items))


def test_name_that_cannot_be_stored_is_refused_like_any_other_bad_value(
    shelf: tuple[TestClient, Settings],
) -> None:
    client, settings = shelf
    before = everything(settings)
    # 짝이 없는 대리 문자(\ud83d). JSON으로는 읽히지만 DB에 글자로 넣을 수 없다.
    document = changed("item", "name", "\ud83d")
    assert "\\ud83d" in json.dumps(document)

    checked = post(client, "check", document)
    restored = post(client, "restore", document)

    assert everything(settings) == before
    # 확인이 받아 준 파일을 되돌리기가 처리하지 못하는 일은 없어야 한다.
    assert restored.status_code == 422
    assert restored.json() == INVALID_BACKUP
    assert checked.status_code == 422


def test_refusal_does_not_say_which_value_was_wrong(shelf: tuple[TestClient, Settings]) -> None:
    client, _ = shelf

    response = post(client, "restore", changed("price", "price", 10_000_001))

    # 문구는 하나뿐이다. 내부 설명이나 파일의 값을 응답에 넣지 않는다.
    assert response.json() == INVALID_BACKUP
    assert "10000001" not in response.text


def test_refusal_is_noted_without_the_values_of_the_file(
    shelf: tuple[TestClient, Settings], caplog
) -> None:
    client, _ = shelf
    caplog.set_level(logging.INFO, logger="figurevault")
    document = changed("price", "price", 10_000_001)
    part(document, "purchase")["amount"] = 7_654_321

    post(client, "restore", document)

    # 거절한 이유는 도구의 기록에 남기고, 구매 기록의 값은 적지 않는다 (기획서 9.4).
    assert "invalid_backup" in caplog.text
    assert "7654321" not in caplog.text
    assert "10000001" not in caplog.text
    assert "[예약판매]" not in caplog.text


# --- 더 새 형식 ---


@pytest.mark.parametrize("file_format", [2, 3, 2**31])
def test_backup_from_a_newer_version_is_refused(
    shelf: tuple[TestClient, Settings], file_format: int
) -> None:
    client, settings = shelf
    before = everything(settings)
    # 더 새 형식에는 이 버전이 모르는 속성이 들어 있을 수 있다.
    document = backup_document(format=file_format, encrypted=False)
    document["items"][0]["note"] = "새 버전의 속성"

    for action in ("check", "restore"):
        response = post(client, action, document)
        assert response.status_code == 422
        assert response.json() == BACKUP_TOO_NEW
    assert everything(settings) == before


def test_newer_format_of_another_program_is_just_invalid(
    shelf: tuple[TestClient, Settings],
) -> None:
    assert_refused(*shelf, backup_document(app="OtherTool", format=2))


# --- 본문의 크기와 모양 ---


def body_of(action: str) -> str:
    return f"/api/backup/{action}"


@pytest.mark.parametrize("action", ["check", "restore"])
def test_body_over_the_limit_is_refused(
    client: TestClient, settings: Settings, monkeypatch, action: str
) -> None:
    fill(settings)
    before = everything(settings)
    body = json.dumps(backup_document(items=[])).encode()
    limit = "figurevault.controllers.backup.BACKUP_MAX_BYTES"

    # 딱 한도만큼은 받는다.
    monkeypatch.setattr(limit, len(body))
    assert client.post(body_of("check"), content=body, headers=ORIGIN).status_code == 200

    monkeypatch.setattr(limit, len(body) - 1)
    told = client.post(body_of(action), content=body, headers=ORIGIN)
    # 길이를 알리지 않고 나눠 보내는 경우.
    untold = client.post(body_of(action), content=iter([body[:10], body[10:]]), headers=ORIGIN)
    # 길이를 줄여서 알리는 경우.
    lied = client.post(body_of(action), content=body, headers={**ORIGIN, "Content-Length": "2"})

    assert told.request.headers["content-length"] == str(len(body))
    assert "content-length" not in untold.request.headers
    assert lied.request.headers["content-length"] == "2"
    for response in (told, untold, lied):
        assert response.status_code == 413
        assert response.json() == BACKUP_TOO_LARGE
    assert everything(settings) == before


def test_body_limit_is_twenty_megabytes(client: TestClient, settings: Settings) -> None:
    fill(settings)
    before = everything(settings)
    document = json.dumps(backup_document()).encode()
    # JSON은 뒤에 붙은 공백을 따지지 않으므로 공백으로 크기를 맞춘다. 한도는 20×1024×1024바이트다.
    at_the_limit = document + b" " * (20 * 1024 * 1024 - len(document))
    over = at_the_limit + b" "

    assert client.post(body_of("check"), content=at_the_limit, headers=ORIGIN).status_code == 200
    for action in ("check", "restore"):
        response = client.post(body_of(action), content=over, headers=ORIGIN)
        assert response.status_code == 413
        assert response.json() == BACKUP_TOO_LARGE
    assert everything(settings) == before


@pytest.mark.parametrize("action", ["check", "restore"])
@pytest.mark.parametrize(
    "declared",
    [b"\xb2", b"\xb9\xb2\xb3", b"\xd9\xa3", b"12a", b"-1", b"1e3", b"+5", b" 5", b""],
    ids=[
        "superscript",
        "superscripts",
        "arabic-digit",
        "12a",
        "minus",
        "1e3",
        "plus",
        "blank",
        "empty",
    ],
)
def test_body_is_measured_when_its_declared_length_is_not_a_number(
    client: TestClient, settings: Settings, monkeypatch, action: str, declared: bytes
) -> None:
    fill(settings)
    before = everything(settings)
    body = json.dumps(backup_document(items=[])).encode()
    headers = [(b"Origin", BASE_URL.encode()), (b"Content-Length", declared)]

    # 숫자처럼 보이는 글자(²)에 넘어가 서버 안의 오류로 끝나지 않는다. 본문의 길이로 판단한다.
    within = client.post(body_of("check"), content=body, headers=headers)
    monkeypatch.setattr("figurevault.controllers.backup.BACKUP_MAX_BYTES", len(body) - 1)
    over = client.post(body_of(action), content=body, headers=headers)

    assert within.request.headers.raw[-1] == (b"Content-Length", declared)
    assert within.status_code == 200
    assert over.status_code == 413
    assert over.json() == BACKUP_TOO_LARGE
    assert everything(settings) == before


UNREADABLE = [
    pytest.param(b"", id="empty"),
    pytest.param(b"FigureVault", id="plain-text"),
    pytest.param(b'{"app": "FigureVault"', id="cut-off"),
    pytest.param(b"app=FigureVault&format=1", id="form"),
    pytest.param(b"PK\x03\x04\x14\x00\x00\x00", id="zip"),
    pytest.param(b'{"app": "\xff\xfe"}', id="bad-utf8"),
    pytest.param(b"\xff\xfe\x00", id="bad-utf16"),
    pytest.param(b"[" * 100_000, id="deep-arrays"),
    pytest.param(b'{"a":' * 100_000, id="deep-objects"),
    pytest.param(b'{"format": ' + b"9" * 5000 + b"}", id="huge-number"),
    pytest.param(b'{"app": NaN}', id="nan"),
]


@pytest.mark.parametrize("body", UNREADABLE)
def test_unreadable_body_is_refused_and_the_server_stays_up(
    shelf: tuple[TestClient, Settings], body: bytes
) -> None:
    client, settings = shelf
    before = everything(settings)

    for action in ("check", "restore"):
        response = client.post(body_of(action), content=body, headers=ORIGIN)
        assert response.status_code == 422, action
        assert response.json() == INVALID_BACKUP, action

    assert everything(settings) == before
    assert client.get("/api/health").status_code == 200
    assert post(client, "check", backup_document()).status_code == 200


# --- DB 오류와 구매 기록의 값 ---


def refuse_new_payments(settings: Settings) -> None:
    """결제 기록을 넣을 때마다 DB가 오류를 내게 한다."""
    with db(settings) as session:
        session.execute(
            text(
                "CREATE TRIGGER refuse_payments BEFORE INSERT ON purchases "
                "BEGIN SELECT RAISE(ABORT, 'payments are refused'); END"
            )
        )
        session.commit()


def test_database_error_while_restoring_is_noted_without_the_payments(
    client: TestClient, settings: Settings, caplog
) -> None:
    fill(settings)
    refuse_new_payments(settings)
    before = everything(settings)
    document = changed("purchase", "amount", 7_654_321)
    part(document, "purchase")["date"] = "2019-03-07"

    response = post(client, "restore", document)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    # 되거나 전혀 안 되거나다. 먼저 지운 기록도 되돌아와 있다.
    assert everything(settings) == before
    # 오류의 자세한 내용은 기록에 남기되, 넣으려던 값은 적지 않는다 (기획서 9.4).
    assert "처리하지 못한 오류" in caplog.text
    assert "payments are refused" in caplog.text
    assert "7654321" not in caplog.text
    assert "2019-03-07" not in caplog.text
    assert "7654321" not in response.text


def test_database_error_while_adding_a_payment_is_noted_without_the_payment(
    client: TestClient, settings: Settings, caplog
) -> None:
    register(client, 1001)
    item_id = client.get("/api/items").json()["items"][0]["id"]
    refuse_new_payments(settings)

    response = client.post(
        f"/api/items/{item_id}/purchases",
        json={"amount": 7_654_321, "date": "2019-03-07"},
        headers=ORIGIN,
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert rows(settings, Purchase) == 0
    assert "처리하지 못한 오류" in caplog.text
    assert "payments are refused" in caplog.text
    assert "7654321" not in caplog.text
    assert "2019-03-07" not in caplog.text


def test_database_errors_never_carry_the_values_being_stored(session_factory) -> None:
    with session_factory() as session:
        session.execute(
            text(
                "CREATE TRIGGER refuse_payments BEFORE INSERT ON purchases "
                "BEGIN SELECT RAISE(ABORT, 'payments are refused'); END"
            )
        )
        session.add(
            Item(
                product_no=1001,
                name="시험용 피규어",
                status=ItemStatus.RESERVED,
                tracking=True,
                consecutive_failures=0,
                created_at=datetime(2026, 11, 1, tzinfo=UTC),
            )
        )
        session.flush()
        session.add(
            Purchase(
                item_id=1,
                amount=7_654_321,
                paid_on=date(2019, 3, 7),
                created_at=datetime(2026, 11, 1, tzinfo=UTC),
            )
        )

        with pytest.raises(DBAPIError) as raised:
            session.flush()

    # 예외의 글이 그대로 기록 파일에 간다.
    assert "payments are refused" in str(raised.value)
    assert "7654321" not in str(raised.value)
    assert "2019-03-07" not in str(raised.value)


# --- 되돌린 뒤의 수집 ---


def test_restored_items_are_collected_like_any_other(
    session_factory, clock: FakeClock, shop: Shop
) -> None:
    # 시계는 11월 30일 03:00(UTC)이다.
    backup = Backup(session_factory, now=clock.now, local_tz=UTC)
    due = backup_item(
        1001,
        last_fetched_at="2026-11-29T04:00:12Z",
        last_attempt_at="2026-11-29T04:00:10Z",
        prices=[{"fetched_at": "2026-11-29T04:00:12Z", "price": 120_000, "sold_out": False}],
    )
    # 오늘 이미 시도한 상품과 추적을 끈 상품은 수집하지 않는다.
    tried_today = backup_item(1002, last_attempt_at="2026-11-30T00:30:00Z")
    untracked = backup_item(1003, tracking=False, last_attempt_at="2026-11-29T04:00:10Z")
    backup.restore(backup_document(items=[due, tried_today, untracked]))
    fetcher = make_fetcher(session_factory, clock, shop)
    collection = PriceCollection(
        session_factory, fetcher, now=clock.now, monotonic=clock.monotonic, local_tz=UTC
    )

    clock.advance(hours=1)
    run = asyncio.run(collection.collect_due())

    assert run == CollectionRun(collected=1)
    assert [int(request.url.params["product_no"]) for request in shop.requests] == [1001]
    with session_factory() as session:
        item = session.scalar(select(Item).where(Item.product_no == 1001))
        prices = select(PriceSnapshot.price).where(PriceSnapshot.item_id == item.id)
        # 시험용 샵의 값(100,000원)이 되돌린 기록 뒤에 붙는다.
        assert list(session.scalars(prices.order_by(PriceSnapshot.id))) == [120_000, 100_000]
        assert item.last_fetch_success_at == clock.now()
        assert item.consecutive_failures == 0
    # 되돌린 기록과 견줘 내린 값을 알아챈다.
    assert [(event.name, event.price, event.dropped_by) for event in run.events] == [
        ("[예약판매] 상품명", 100_000, 20_000)
    ]
