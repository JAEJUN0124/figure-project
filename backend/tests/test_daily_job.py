"""수집을 돌리는 반복과, 서버가 그것을 켜고 끄는지 확인한다."""

from __future__ import annotations

import asyncio
import logging

import pytest
from fastapi.testclient import TestClient

from figurevault import __main__ as entry
from figurevault.app import create_app
from figurevault.config import COLLECTION_CHECK_INTERVAL_SECONDS, Settings
from figurevault.jobs.daily_collection import run_daily_collection
from figurevault.models.collection import CollectionRun
from tests.test_api import BASE_URL, FakeFetcher


class FakeCollection:
    def __init__(self, outcomes: list) -> None:
        self.outcomes = outcomes
        self.calls = 0

    async def collect_due(self) -> CollectionRun:
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else CollectionRun()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class Sleeps:
    """정해 둔 횟수만큼 기다린 뒤 서버가 꺼지는 것처럼 취소한다."""

    def __init__(self, times: int) -> None:
        self.times = times
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)
        if len(self.waits) >= self.times:
            raise asyncio.CancelledError


def test_job_checks_again_every_interval_until_cancelled() -> None:
    collection = FakeCollection([CollectionRun(collected=2), CollectionRun()])
    sleeps = Sleeps(3)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_daily_collection(collection, sleep=sleeps))

    assert collection.calls == 3
    assert sleeps.waits == [COLLECTION_CHECK_INTERVAL_SECONDS] * 3


def test_an_error_does_not_end_the_job(caplog) -> None:
    collection = FakeCollection([RuntimeError("DB가 잠김"), CollectionRun(collected=1)])
    sleeps = Sleeps(2)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_daily_collection(collection, sleep=sleeps))

    assert collection.calls == 2
    assert "수집 작업 중 오류" in caplog.text


def test_job_notes_why_collection_stopped(caplog) -> None:
    caplog.set_level(logging.INFO, logger="figurevault")
    collection = FakeCollection(
        [
            CollectionRun(collected=2, failed=1, stopped=True, cause="refused"),
            CollectionRun(stopped=True, cause="unreachable"),
            # 이미 멈춘 상태에서 확인만 한 회차는 아무것도 남기지 않는다.
            CollectionRun(stopped=True),
        ]
    )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_daily_collection(collection, sleep=Sleeps(3)))

    assert [record.getMessage() for record in caplog.records] == [
        "수집: 성공 2건, 실패 1건",
        "샵이 요청을 거절했습니다. 오늘은 수집을 멈춥니다.",
        "샵에 연결하지 못했습니다. 60분 뒤에 수집을 다시 시도합니다.",
    ]


def test_server_runs_the_job_only_while_it_is_up(monkeypatch, settings: Settings) -> None:
    events: list[str] = []

    async def fake_job(collection, **_options) -> None:
        events.append("시작")
        assert collection is app.state.collection
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("취소")
            raise

    monkeypatch.setattr("figurevault.app.run_daily_collection", fake_job)
    app = create_app(settings, fetcher=FakeFetcher(), auto_collect=True)

    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/health").status_code == 200
        assert events == ["시작"]

    assert events == ["시작", "취소"]


def test_job_is_off_unless_asked(monkeypatch, settings: Settings) -> None:
    async def fake_job(collection, **_options) -> None:
        raise AssertionError("수집 반복이 켜짐")

    monkeypatch.setattr("figurevault.app.run_daily_collection", fake_job)

    with TestClient(create_app(settings, fetcher=FakeFetcher()), base_url=BASE_URL) as client:
        assert client.get("/api/health").status_code == 200


def test_entry_point_turns_the_job_on(monkeypatch, settings: Settings) -> None:
    served = []
    monkeypatch.setattr(entry, "load_settings", lambda: settings)
    monkeypatch.setattr(entry, "probe_port", lambda _settings: entry.PORT_FREE)
    # 서버를 실제로 띄우지 않는다. 띄우려던 서버의 앱만 받아 둔다.
    monkeypatch.setattr(
        entry.uvicorn.Server, "run", lambda server, **_options: served.append(server.config.app)
    )

    logger = logging.getLogger("figurevault")
    try:
        assert entry.main(["--no-browser"]) == 0

        assert served[0].state.auto_collect is True
        # 수집 결과가 실행 창에 보이도록 도구의 기록을 연결한다.
        assert logger.isEnabledFor(logging.INFO)
        assert len(logger.handlers) == 1
        entry.show_tool_log()
        assert len(logger.handlers) == 1
    finally:
        # 다른 테스트가 기록을 붙잡을 수 있게 되돌린다.
        logger.handlers.clear()
        logger.setLevel(logging.NOTSET)
        logger.propagate = True
        served[0].state.engine.dispose()
