from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from figurevault.config import Settings
from figurevault.db import create_db_engine, make_session_factory, run_migrations

START = datetime(2026, 11, 30, 3, 0, 0, tzinfo=UTC)


class FakeClock:
    """시계와 대기 함수를 대신한다. 기다린 만큼 시각이 흐른다."""

    def __init__(self, start: datetime = START) -> None:
        self.current = start
        self.elapsed = 1000.0
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        """PC의 시계. 사용자가 바꾸거나 동기화로 뛸 수 있다."""
        return self.current

    def monotonic(self) -> float:
        """뒤로 가지 않는 시계."""
        return self.elapsed

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.advance(seconds=seconds)

    def advance(self, **kwargs) -> None:
        """시간이 흐른다. 두 시계가 함께 간다."""
        delta = timedelta(**kwargs)
        self.current += delta
        self.elapsed += delta.total_seconds()

    def set_pc_clock(self, **kwargs) -> None:
        """PC의 시계만 바뀐다. 실제 시간은 흐르지 않는다."""
        self.current += timedelta(**kwargs)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "static")


@pytest.fixture
def session_factory(settings: Settings) -> Iterator[sessionmaker[Session]]:
    settings.data_dir.mkdir(parents=True)
    engine = create_db_engine(settings.db_url)
    run_migrations(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()
