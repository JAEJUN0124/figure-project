"""DB 위치와 마이그레이션을 확인한다."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text

from figurevault.config import Settings, default_data_dir
from figurevault.db import MIGRATIONS_DIR, create_db_engine, make_session_factory, run_migrations
from figurevault.models import FetchLog, Item, PriceSnapshot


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

    assert {"items", "price_snapshots", "fetch_log", "app_state"} <= tables
    assert columns == {
        "id",
        "product_no",
        "name",
        "image_url",
        "status",
        "tracking",
        "purchase_price",
        "purchase_date",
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
