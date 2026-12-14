"""DB 위치와 마이그레이션을 확인한다."""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, select, text

from figurevault.config import Settings, default_data_dir
from figurevault.db import MIGRATIONS_DIR, create_db_engine, make_session_factory, run_migrations
from figurevault.models import FetchLog, Item, PriceSnapshot, Purchase


def test_migration_creates_tables(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True)
    engine = create_db_engine(settings.db_url)
    try:
        run_migrations(engine)
        run_migrations(engine)  # 실행할 때마다 불러도 문제가 없어야 한다.

        tables = set(inspect(engine).get_table_names())
        columns = {column["name"] for column in inspect(engine).get_columns("items")}
    finally:
        engine.dispose()

    assert {"items", "price_snapshots", "purchases", "fetch_log", "app_state"} <= tables
    assert columns == {
        "id",
        "product_no",
        "name",
        "image_url",
        "status",
        "tracking",
        "quantity",
        "last_fetch_success_at",
        "last_fetch_attempt_at",
        "consecutive_failures",
        "created_at",
    }
    assert settings.db_path.is_file()


def test_upgrade_keeps_items_registered_before_daily_collection(settings: Settings) -> None:
    """단계 1에서 만든 DB를 그대로 올려 쓴다. 등록한 날을 수집을 시도한 날로 본다."""
    settings.data_dir.mkdir(parents=True)
    engine = create_db_engine(settings.db_url)
    try:
        config = _config()
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0001")
            connection.execute(
                text(
                    "INSERT INTO items (product_no, name, status, tracking, "
                    "last_fetch_success_at, consecutive_failures, created_at) "
                    "VALUES (1001, '상품', 'wishlist', 1, "
                    "'2026-11-30 04:00:00.000000', 0, '2026-11-29 00:00:00.000000')"
                )
            )

        run_migrations(engine)

        with make_session_factory(engine)() as session:
            item = session.scalar(select(Item))
    finally:
        engine.dispose()

    assert item.name == "상품"
    assert item.last_fetch_attempt_at == datetime(2026, 11, 30, 4, 0, tzinfo=UTC)


def _config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    return config


def test_upgrade_continues_after_being_cut_off(settings: Settings) -> None:
    """올리는 도중에 꺼져 열만 생기고 버전은 그대로인 DB도 다음에 켤 때 이어서 올라간다."""
    settings.data_dir.mkdir(parents=True)
    engine = create_db_engine(settings.db_url)
    try:
        config = _config()
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0001")
            connection.execute(text("ALTER TABLE items ADD COLUMN last_fetch_attempt_at DATETIME"))

        run_migrations(engine)

        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert "app_state" in tables


def test_downgrade_keeps_the_price_history(session_factory, settings: Settings) -> None:
    """표를 고치다가 그 상품들의 가격 기록까지 지우는 일이 없어야 한다 (기획서 4장)."""
    with session_factory() as session:
        item = Item(
            product_no=1001,
            name="상품",
            status="wishlist",
            tracking=True,
            consecutive_failures=0,
            created_at=datetime(2026, 11, 29, tzinfo=UTC),
        )
        session.add(item)
        session.flush()
        session.add_all(
            PriceSnapshot(
                item_id=item.id,
                fetched_at=datetime(2026, 11, 29 + n, tzinfo=UTC),
                price=1000 + n,
                sold_out=False,
            )
            for n in range(2)
        )
        session.commit()

    engine = create_db_engine(settings.db_url)
    try:
        config = _config()
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.downgrade(config, "0001")
        columns = {column["name"] for column in inspect(engine).get_columns("items")}
        run_migrations(engine)
        with make_session_factory(engine)() as session:
            prices = list(session.scalars(select(PriceSnapshot.price).order_by(PriceSnapshot.id)))
    finally:
        engine.dispose()

    assert "last_fetch_attempt_at" not in columns
    assert prices == [1000, 1001]


# --- 0003: 수량과 여러 건의 결제 기록 ---

# 단계 3까지의 DB(0002)에 들어 있던 상품. 구매금액과 구매일을 상품에 하나씩 적었다.
# (id, 상품 번호, 구매금액, 구매일, 등록한 시각)
_OLD_ITEMS = [
    (1, 1001, 330_000, "2026-11-03", "2026-10-30 12:00:00.000000"),
    (2, 1002, 50_000, None, "2026-10-31 12:00:00.000000"),  # 금액만 적음
    (3, 1003, None, "2026-11-05", "2026-11-01 12:00:00.000000"),  # 날짜만 적음
    (4, 1004, None, None, "2026-11-02 12:00:00.000000"),
    (5, 1005, 0, "2026-11-07", "2026-11-03 12:00:00.000000"),  # 0원(받은 것)
]
# (상품 id, 가격, 품절 여부)
_OLD_PRICES = [(1, 34_900, 0), (1, 32_900, 1), (3, 79_800, 0), (4, 12_000, 0), (4, 11_000, 0)]
# 위 상품을 올린 뒤의 결제 기록. (상품 id, 낸 돈, 낸 날, 적은 시각)
_MOVED_PAYMENTS = [
    (1, 330_000, date(2026, 11, 3), datetime(2026, 10, 30, 12, tzinfo=UTC)),
    (2, 50_000, date(2026, 10, 31), datetime(2026, 10, 31, 12, tzinfo=UTC)),
    (5, 0, date(2026, 11, 7), datetime(2026, 11, 3, 12, tzinfo=UTC)),
]
_ITEM_COLUMNS = {
    "id",
    "product_no",
    "name",
    "image_url",
    "status",
    "tracking",
    "quantity",
    "last_fetch_success_at",
    "last_fetch_attempt_at",
    "consecutive_failures",
    "created_at",
}


def _stage_3_database(settings: Settings, items=_OLD_ITEMS, prices=_OLD_PRICES) -> Engine:
    """0002까지 올린 DB에 상품과 가격 기록을 넣어 돌려준다."""
    settings.data_dir.mkdir(parents=True)
    engine = create_db_engine(settings.db_url)
    config = _config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0002")
        for item_id, product_no, price, bought_on, created_at in items:
            connection.execute(
                text(
                    "INSERT INTO items (id, product_no, name, status, tracking, purchase_price, "
                    "purchase_date, last_fetch_success_at, last_fetch_attempt_at, "
                    "consecutive_failures, created_at) "
                    "VALUES (:id, :product_no, :name, 'owned', 0, :price, :bought_on, "
                    ":created_at, :created_at, 0, :created_at)"
                ),
                {
                    "id": item_id,
                    "product_no": product_no,
                    "name": f"상품 {product_no}",
                    "price": price,
                    "bought_on": bought_on,
                    "created_at": created_at,
                },
            )
        for n, (item_id, price, sold_out) in enumerate(prices):
            connection.execute(
                text(
                    "INSERT INTO price_snapshots (item_id, fetched_at, price, sold_out) "
                    "VALUES (:item_id, :fetched_at, :price, :sold_out)"
                ),
                {
                    "item_id": item_id,
                    "fetched_at": f"2026-11-{10 + n:02d} 04:00:00.000000",
                    "price": price,
                    "sold_out": sold_out,
                },
            )
    return engine


def _payments(engine: Engine) -> list[tuple]:
    with make_session_factory(engine)() as session:
        query = select(Purchase.item_id, Purchase.amount, Purchase.paid_on, Purchase.created_at)
        return [tuple(row) for row in session.execute(query.order_by(Purchase.id))]


def _prices(engine: Engine) -> list[tuple]:
    with make_session_factory(engine)() as session:
        query = select(PriceSnapshot.item_id, PriceSnapshot.price, PriceSnapshot.sold_out)
        return [tuple(row) for row in session.execute(query.order_by(PriceSnapshot.id))]


def _item_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("items")}


def test_upgrade_moves_the_purchase_record_into_payments(settings: Settings) -> None:
    """상품에 하나씩 두던 구매금액과 구매일이 결제 한 건이 된다."""
    engine = _stage_3_database(settings)
    try:
        run_migrations(engine)

        payments = _payments(engine)
        prices = _prices(engine)
        columns = _item_columns(engine)
        with make_session_factory(engine)() as session:
            items = session.execute(select(Item.id, Item.name, Item.quantity)).all()
    finally:
        engine.dispose()

    # 금액만 적은 것은 등록한 날에 낸 것으로 둔다. 날짜만 적은 것은 옮길 값이 없다.
    assert payments == _MOVED_PAYMENTS
    # 수량은 모두 1에서 시작한다.
    assert [tuple(row) for row in items] == [
        (item_id, f"상품 {product_no}", 1) for item_id, product_no, *_ in _OLD_ITEMS
    ]
    # 가격 기록은 그대로다.
    assert prices == [(item_id, price, bool(sold_out)) for item_id, price, sold_out in _OLD_PRICES]
    assert columns == _ITEM_COLUMNS


@pytest.mark.parametrize(
    "registered_at",
    [
        pytest.param("2026-10-31 03:00:00.000000", id="registered-at-03-utc"),
        pytest.param("2026-10-31 20:00:00.000000", id="registered-at-20-utc"),
    ],
)
def test_upgrade_dates_an_undated_payment_by_the_local_day_of_registration(
    settings: Settings, registered_at: str
) -> None:
    """날짜는 PC의 현지 날짜다 (docs/api.md 1장). 등록한 날도 그 날짜로 읽는다.

    등록한 시각은 UTC로 저장돼 있다. UTC보다 앞선 시간대(한국 등)에서는 UTC 20시가,
    뒤진 시간대에서는 UTC 3시가 현지 날짜와 UTC 날짜가 다른 때다.
    """
    engine = _stage_3_database(settings, items=[(1, 1001, 50_000, None, registered_at)], prices=[])
    try:
        run_migrations(engine)
        payments = _payments(engine)
    finally:
        engine.dispose()

    registered = datetime.fromisoformat(registered_at).replace(tzinfo=UTC)
    assert [paid_on for _, _, paid_on, _ in payments] == [registered.astimezone().date()]


_ADD_QUANTITY = "ALTER TABLE items ADD COLUMN quantity INTEGER DEFAULT '1' NOT NULL"
_CREATE_PURCHASES = (
    "CREATE TABLE purchases (id INTEGER NOT NULL PRIMARY KEY, "
    "item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE, "
    "amount INTEGER NOT NULL, paid_on DATE NOT NULL, created_at DATETIME NOT NULL)"
)
_CREATE_INDEX = "CREATE INDEX ix_purchases_item ON purchases (item_id)"
_MOVE_PAYMENTS = (
    "INSERT INTO purchases (item_id, amount, paid_on, created_at) VALUES "
    "(1, 330000, '2026-11-03', '2026-10-30 12:00:00.000000'), "
    "(2, 50000, '2026-10-31', '2026-10-31 12:00:00.000000'), "
    "(5, 0, '2026-11-07', '2026-11-03 12:00:00.000000')"
)
_DROP_PRICE = "ALTER TABLE items DROP COLUMN purchase_price"


@pytest.mark.parametrize(
    "done_before_the_cut",
    [
        pytest.param([_ADD_QUANTITY], id="quantity-column"),
        pytest.param([_ADD_QUANTITY, _CREATE_PURCHASES, _CREATE_INDEX], id="payments-table"),
        pytest.param(
            [_ADD_QUANTITY, _CREATE_PURCHASES, _CREATE_INDEX, _MOVE_PAYMENTS], id="payments-moved"
        ),
        pytest.param(
            [_ADD_QUANTITY, _CREATE_PURCHASES, _CREATE_INDEX, _MOVE_PAYMENTS, _DROP_PRICE],
            id="one-old-column-dropped",
        ),
    ],
)
def test_upgrade_to_payments_continues_after_being_cut_off(
    settings: Settings, done_before_the_cut: list[str]
) -> None:
    """올리는 도중에 꺼져 버전은 0002인데 일부만 바뀐 DB. 이어 올려도 결제가 두 번 생기지 않는다."""
    engine = _stage_3_database(settings)
    try:
        with engine.begin() as connection:
            for statement in done_before_the_cut:
                connection.execute(text(statement))

        run_migrations(engine)
        run_migrations(engine)

        payments = _payments(engine)
        prices = _prices(engine)
        columns = _item_columns(engine)
        indexes = {index["name"] for index in inspect(engine).get_indexes("purchases")}
    finally:
        engine.dispose()

    assert payments == _MOVED_PAYMENTS
    assert prices == [(item_id, price, bool(sold_out)) for item_id, price, sold_out in _OLD_PRICES]
    assert columns == _ITEM_COLUMNS
    assert indexes == {"ix_purchases_item"}


def test_upgrade_cut_off_before_the_index_still_makes_it(settings: Settings) -> None:
    """결제 기록 표만 생기고 색인은 아직인 때에 꺼졌다. 이어 올리면 색인까지 생긴다."""
    engine = _stage_3_database(settings)
    try:
        with engine.begin() as connection:
            connection.execute(text(_ADD_QUANTITY))
            connection.execute(text(_CREATE_PURCHASES))

        run_migrations(engine)

        payments = _payments(engine)
        indexes = {index["name"] for index in inspect(engine).get_indexes("purchases")}
    finally:
        engine.dispose()

    assert payments == _MOVED_PAYMENTS
    assert indexes == {"ix_purchases_item"}


def test_downgrade_from_payments_keeps_the_price_history(
    session_factory, settings: Settings
) -> None:
    """여러 건의 결제는 구매금액 하나(합계)로 돌아가고, 가격 기록은 그대로다."""
    with session_factory() as session:
        paid = Item(
            product_no=1001,
            name="예약금과 잔금을 낸 상품",
            status="owned",
            tracking=False,
            quantity=2,
            consecutive_failures=0,
            created_at=datetime(2026, 9, 1, tzinfo=UTC),
        )
        unpaid = Item(
            product_no=1002,
            name="결제를 적지 않은 상품",
            status="wishlist",
            tracking=True,
            consecutive_failures=0,
            created_at=datetime(2026, 9, 2, tzinfo=UTC),
        )
        session.add_all([paid, unpaid])
        session.flush()
        session.add_all(
            PriceSnapshot(
                item_id=item.id,
                fetched_at=datetime(2026, 11, 29 + n, tzinfo=UTC),
                price=1000 * item.id + n,
                sold_out=False,
            )
            for item in (paid, unpaid)
            for n in range(2)
        )
        # 늦게 낸 것을 먼저 적었다.
        session.add_all(
            Purchase(
                item_id=paid.id,
                amount=amount,
                paid_on=paid_on,
                created_at=datetime(2026, 11, 21, tzinfo=UTC),
            )
            for amount, paid_on in [(100_000, date(2026, 11, 20)), (30_000, date(2026, 10, 2))]
        )
        session.commit()
        paid_id = paid.id

    engine = create_db_engine(settings.db_url)
    try:
        prices_before = _prices(engine)
        config = _config()
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.downgrade(config, "0002")
            old_records = connection.execute(
                text("SELECT product_no, purchase_price, purchase_date FROM items ORDER BY id")
            ).all()
        tables = set(inspect(engine).get_table_names())
        columns = _item_columns(engine)
        prices_after_downgrade = _prices(engine)

        run_migrations(engine)

        payments = _payments(engine)
        prices_after_upgrade = _prices(engine)
    finally:
        engine.dispose()

    # 금액은 더한 값, 날짜는 가장 늦게 낸 날이 된다. 결제가 없던 상품은 비어 있다.
    assert [tuple(row) for row in old_records] == [
        (1001, 130_000, "2026-11-20"),
        (1002, None, None),
    ]
    assert "purchases" not in tables
    assert "quantity" not in columns
    assert {"purchase_price", "purchase_date"} <= columns
    assert len(prices_before) == 4
    assert prices_after_downgrade == prices_before
    assert prices_after_upgrade == prices_before
    # 다시 올리면 합친 한 건이 결제 기록으로 돌아온다.
    assert [(item_id, amount, paid_on) for item_id, amount, paid_on, _ in payments] == [
        (paid_id, 130_000, date(2026, 11, 20))
    ]


def test_times_are_stored_as_utc(session_factory) -> None:
    kst = timezone(timedelta(hours=9))
    with session_factory() as session:
        session.add(FetchLog(requested_at=datetime(2026, 11, 30, 13, 0, tzinfo=kst)))
        session.commit()
    with session_factory() as session:
        stored = session.scalar(select(FetchLog.requested_at))

    assert stored == datetime(2026, 11, 30, 4, 0, tzinfo=UTC)
    assert stored.tzinfo is not None


def test_naive_times_are_refused(session_factory) -> None:
    with session_factory() as session:
        session.add(FetchLog(requested_at=datetime(2026, 11, 30, 13, 0)))
        with pytest.raises(Exception, match="시간대"):
            session.commit()


@pytest.mark.parametrize("name", ["per%cent", "per%41cent", "한글 폴더 #1 & 2"])
def test_database_opens_in_folders_with_special_characters(tmp_path: Path, name: str) -> None:
    settings = Settings(data_dir=tmp_path / name)
    settings.data_dir.mkdir()
    engine = create_db_engine(settings.db_url)
    try:
        run_migrations(engine)
    finally:
        engine.dispose()

    assert (tmp_path / name / "figurevault.db").is_file()


def test_data_folder_can_be_overridden(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FIGUREVAULT_DATA_DIR", str(tmp_path / "custom"))

    assert default_data_dir() == tmp_path / "custom"
    assert Settings().db_path == tmp_path / "custom" / "figurevault.db"


def test_data_folder_is_the_user_data_folder(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("FIGUREVAULT_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))

    folder = default_data_dir()

    assert folder.name == "FigureVault"
    if sys.platform == "win32":
        assert folder == tmp_path / "Roaming" / "FigureVault"
    # 저장소나 패키지 폴더 안이 아니어야 한다.
    package_dir = Path(__file__).resolve().parents[1]
    assert package_dir not in folder.parents
