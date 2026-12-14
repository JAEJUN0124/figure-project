"""설정(docs/api.md 5장)과 변동 알림(기획서 F-07)을 확인한다.

자동 실행과 알림은 Windows용 실행 파일로 떴을 때만 있다. 여기서는 같은 모양의 가짜를 끼운다.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient

from figurevault.app import create_app
from figurevault.config import Settings
from figurevault.jobs.daily_collection import run_daily_collection
from figurevault.models import AppState
from figurevault.models.collection import CollectionRun, PriceEvent
from figurevault.models.preferences import NOTIFY_KEY
from figurevault.views.notice_view import render_notice
from tests.test_api import BASE_URL, ORIGIN, FakeFetcher, db
from tests.test_daily_job import FakeCollection, Sleeps

NOT_AVAILABLE = {
    "error": {"code": "not_available", "message": "지금 실행 방식에서는 쓸 수 없는 설정입니다."}
}
VALIDATION_ERROR = {"error": {"code": "validation_error", "message": "입력한 값을 확인해 주세요."}}
FORBIDDEN = {"error": {"code": "forbidden", "message": "허용되지 않은 요청입니다."}}

DROP = PriceEvent(
    item_id=1, name="[예약판매] 시험용 피규어", price=32_900, dropped_by=2_000, restocked=False
)
RESTOCK = PriceEvent(
    item_id=2, name="다시 들어온 피규어", price=58_000, dropped_by=0, restocked=True
)
BOTH = PriceEvent(item_id=3, name="둘 다인 피규어", price=45_000, dropped_by=5_000, restocked=True)


class FakeAutostart:
    """Windows의 시작 프로그램 등록을 대신한다."""

    def __init__(self, on: bool = False) -> None:
        self.on = on
        self.changes: list[bool] = []
        # 정책이나 다른 프로그램이 등록을 막았을 때 Windows가 내는 오류.
        self.error: OSError | None = None

    def enabled(self) -> bool:
        return self.on

    def set(self, enabled: bool) -> None:
        if self.error is not None:
            raise self.error
        self.changes.append(enabled)
        self.on = enabled


class Notices:
    """트레이 아이콘이 띄우는 알림을 대신 받아 둔다."""

    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> None:
        self.shown.append((title, body))


@contextmanager
def running(settings: Settings, **desktop) -> Iterator[TestClient]:
    """`desktop`에는 실행 파일로 떴을 때만 있는 것(autostart, notifier)을 넘긴다."""
    app = create_app(settings, fetcher=FakeFetcher(), **desktop)
    with TestClient(app, base_url=BASE_URL, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def autostart() -> FakeAutostart:
    return FakeAutostart()


@pytest.fixture
def notices() -> Notices:
    return Notices()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """개발 환경에서 띄운 것과 같다. 자동 실행도 트레이 아이콘도 없다."""
    with running(settings) as test_client:
        yield test_client


@pytest.fixture
def desktop(settings: Settings, autostart: FakeAutostart, notices: Notices) -> Iterator[TestClient]:
    """Windows용 실행 파일로 뜬 것과 같다."""
    with running(settings, autostart=autostart, notifier=notices) as test_client:
        yield test_client


def patch(client: TestClient, body: object) -> httpx.Response:
    """본문을 JSON 글자로 보낸다. None은 `null`이 된다."""
    return client.patch(
        "/api/settings",
        content=json.dumps(body),
        headers={**ORIGIN, "Content-Type": "application/json"},
    )


def stored_notify(settings: Settings) -> str | None:
    """app_state에 남은 알림 설정. 고른 적이 없으면 None."""
    with db(settings) as session:
        entry = session.get(AppState, NOTIFY_KEY)
        return None if entry is None else entry.value


# --- 쓸 수 없는 실행 방식 ---


def test_settings_are_not_available_without_the_desktop_parts(client: TestClient) -> None:
    response = client.get("/api/settings")

    assert response.status_code == 200
    assert response.json() == {"autostart": None, "notify": None}


@pytest.mark.parametrize(
    "body",
    [
        {"autostart": True},
        {"autostart": False},
        {"notify": True},
        {"notify": False},
        {"autostart": True, "notify": False},
    ],
)
def test_unavailable_setting_cannot_be_changed(
    client: TestClient, settings: Settings, body: dict
) -> None:
    response = patch(client, body)

    assert response.status_code == 409
    assert response.json() == NOT_AVAILABLE
    assert client.get("/api/settings").json() == {"autostart": None, "notify": None}
    assert stored_notify(settings) is None


# --- 읽기와 바꾸기 ---


def test_settings_start_with_autostart_off_and_notices_on(
    desktop: TestClient, settings: Settings, autostart: FakeAutostart
) -> None:
    response = desktop.get("/api/settings")

    assert response.status_code == 200
    assert response.json() == {"autostart": False, "notify": True}
    # 읽기만 해서는 아무것도 바뀌지 않는다.
    assert autostart.changes == []
    assert stored_notify(settings) is None


def test_autostart_is_turned_on_and_off(desktop: TestClient, autostart: FakeAutostart) -> None:
    on = patch(desktop, {"autostart": True})

    assert on.status_code == 200
    assert on.json() == {"autostart": True, "notify": True}
    assert desktop.get("/api/settings").json() == {"autostart": True, "notify": True}

    off = patch(desktop, {"autostart": False})

    assert off.status_code == 200
    assert off.json() == {"autostart": False, "notify": True}
    assert autostart.changes == [True, False]


def test_autostart_is_read_from_windows_every_time(
    desktop: TestClient, autostart: FakeAutostart
) -> None:
    # 사용자가 Windows의 설정에서 직접 켜고 끈 것도 그대로 보인다.
    autostart.on = True
    assert desktop.get("/api/settings").json()["autostart"] is True

    autostart.on = False
    assert desktop.get("/api/settings").json()["autostart"] is False
    assert autostart.changes == []


def test_notices_are_turned_off_and_on(
    desktop: TestClient, settings: Settings, autostart: FakeAutostart
) -> None:
    off = patch(desktop, {"notify": False})

    assert off.status_code == 200
    assert off.json() == {"autostart": False, "notify": False}
    assert desktop.get("/api/settings").json() == {"autostart": False, "notify": False}
    assert stored_notify(settings) is not None

    on = patch(desktop, {"notify": True})

    assert on.status_code == 200
    assert on.json() == {"autostart": False, "notify": True}
    # 보내지 않은 설정은 건드리지 않는다.
    assert autostart.changes == []


def test_both_settings_change_in_one_request(desktop: TestClient, autostart: FakeAutostart) -> None:
    response = patch(desktop, {"autostart": True, "notify": False})

    assert response.status_code == 200
    assert response.json() == {"autostart": True, "notify": False}
    assert autostart.changes == [True]


@pytest.mark.parametrize("turn_on", [True, False])
@pytest.mark.parametrize(
    "failure",
    [PermissionError(5, "액세스가 거부되었습니다"), OSError(1450, "시스템 리소스가 부족합니다")],
    ids=["denied", "other"],
)
def test_autostart_that_windows_will_not_register_is_not_available(
    desktop: TestClient, autostart: FakeAutostart, caplog, turn_on: bool, failure: OSError
) -> None:
    autostart.on = not turn_on
    autostart.error = failure

    response = patch(desktop, {"autostart": turn_on})

    # 서버 안의 오류가 아니라, 지금은 쓸 수 없는 설정으로 답한다.
    assert response.status_code == 409
    assert response.json() == NOT_AVAILABLE
    assert autostart.changes == []
    assert desktop.get("/api/settings").json() == {"autostart": not turn_on, "notify": True}
    assert "처리하지 못한 오류" not in caplog.text


def test_notices_stay_as_they_were_when_autostart_cannot_be_registered(
    desktop: TestClient, settings: Settings, autostart: FakeAutostart
) -> None:
    autostart.error = PermissionError(5, "액세스가 거부되었습니다")

    response = patch(desktop, {"autostart": True, "notify": False})

    assert response.status_code == 409
    assert response.json() == NOT_AVAILABLE
    # 함께 보낸 알림 설정도 바뀌지 않는다.
    assert stored_notify(settings) is None
    assert desktop.get("/api/settings").json() == {"autostart": False, "notify": True}


def test_notice_setting_survives_a_restart(settings: Settings, notices: Notices) -> None:
    with running(settings, notifier=notices) as first:
        assert patch(first, {"notify": False}).status_code == 200

    with running(settings, notifier=notices) as second:
        assert second.get("/api/settings").json()["notify"] is False
        assert patch(second, {"notify": True}).status_code == 200

    with running(settings, notifier=notices) as third:
        assert third.get("/api/settings").json()["notify"] is True

    # 트레이 아이콘 없이 뜨면 골라 둔 값이 있어도 쓸 수 없는 설정이다.
    with running(settings) as plain:
        assert plain.get("/api/settings").json()["notify"] is None


def test_each_setting_is_available_on_its_own(
    settings: Settings, autostart: FakeAutostart, notices: Notices
) -> None:
    with running(settings, autostart=autostart) as only_autostart:
        assert only_autostart.get("/api/settings").json() == {"autostart": False, "notify": None}
        assert patch(only_autostart, {"autostart": True}).json() == {
            "autostart": True,
            "notify": None,
        }

    with running(settings, notifier=notices) as only_tray:
        assert only_tray.get("/api/settings").json() == {"autostart": None, "notify": True}
        assert patch(only_tray, {"notify": False}).json() == {"autostart": None, "notify": False}


def test_tray_that_comes_up_later_makes_notices_available(
    client: TestClient, notices: Notices
) -> None:
    # 실행 진입점은 서버를 만든 뒤에 트레이 아이콘을 올리고 알림을 끼운다.
    client.app.state.notifier = notices

    assert client.get("/api/settings").json() == {"autostart": None, "notify": True}
    assert patch(client, {"notify": False}).json() == {"autostart": None, "notify": False}


def test_nothing_changes_when_one_of_the_settings_is_unavailable(
    settings: Settings, autostart: FakeAutostart, notices: Notices
) -> None:
    with running(settings, autostart=autostart) as only_autostart:
        response = patch(only_autostart, {"autostart": True, "notify": False})

        assert response.status_code == 409
        assert response.json() == NOT_AVAILABLE
        assert autostart.changes == []
        assert only_autostart.get("/api/settings").json() == {"autostart": False, "notify": None}
    assert stored_notify(settings) is None

    with running(settings, notifier=notices) as only_tray:
        response = patch(only_tray, {"notify": False, "autostart": True})

        assert response.status_code == 409
        assert response.json() == NOT_AVAILABLE
        assert only_tray.get("/api/settings").json() == {"autostart": None, "notify": True}
    assert stored_notify(settings) is None


# --- 본문 검증과 요청 검사 ---


@pytest.mark.parametrize(
    "body",
    [
        {},
        None,
        [],
        [{"autostart": True}],
        "autostart",
        True,
        1,
        {"autostart": None},
        {"notify": None},
        {"autostart": True, "notify": None},
        {"autostart": None, "notify": False},
        {"autostart": "true"},
        {"autostart": "on"},
        {"autostart": 1},
        {"autostart": 0},
        {"notify": "false"},
        {"notify": 0},
        {"notify": 1.0},
        {"notify": []},
        {"unknown": True},
        {"autostart": True, "unknown": True},
        {"notify": False, "requests_today": 0},
        {"Autostart": True},
    ],
)
def test_settings_validate_the_body(
    desktop: TestClient, settings: Settings, autostart: FakeAutostart, body: object
) -> None:
    response = patch(desktop, body)

    assert response.status_code == 422
    assert response.json() == VALIDATION_ERROR
    # 함께 보낸 맞는 값도 들어가지 않는다.
    assert autostart.changes == []
    assert stored_notify(settings) is None
    assert desktop.get("/api/settings").json() == {"autostart": False, "notify": True}


def patch_raw(client: TestClient, content: bytes) -> httpx.Response:
    return client.patch(
        "/api/settings",
        content=content,
        headers={**ORIGIN, "Content-Type": "application/json"},
    )


@pytest.mark.parametrize("content", [b"", b"{", b"autostart=true", b"{'autostart': true}"])
def test_settings_refuse_a_body_that_is_not_json(
    desktop: TestClient, autostart: FakeAutostart, content: bytes
) -> None:
    response = patch_raw(desktop, content)

    assert response.status_code == 422
    assert response.json() == VALIDATION_ERROR
    assert autostart.changes == []


def test_settings_refuse_a_body_that_is_not_utf8_text(
    desktop: TestClient, autostart: FakeAutostart
) -> None:
    response = patch_raw(desktop, b'{"autostart": true, "\xff": 1}')

    # 본문의 형식이 맞지 않는 것이지 서버 안의 오류가 아니다 (docs/api.md 7장).
    assert autostart.changes == []
    assert response.status_code == 422
    assert response.json() == VALIDATION_ERROR


@pytest.mark.parametrize(
    "headers",
    [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}],
    ids=["no-origin", "other-site", "null"],
)
def test_settings_from_another_origin_are_refused(
    desktop: TestClient, settings: Settings, autostart: FakeAutostart, headers: dict
) -> None:
    response = desktop.patch(
        "/api/settings", json={"autostart": True, "notify": False}, headers=headers
    )

    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert autostart.changes == []
    assert stored_notify(settings) is None


def test_settings_are_read_without_an_origin(desktop: TestClient) -> None:
    # 읽기는 아무것도 바꾸지 않으므로 Origin을 따지지 않는다.
    assert desktop.get("/api/settings").status_code == 200


# --- 알림에 적는 글 ---


def test_notice_of_one_price_drop() -> None:
    assert render_notice([DROP]) == ("가격 내림", "[예약판매] 시험용 피규어 32,900원 ▼ 2,000")


def test_notice_of_one_restock() -> None:
    assert render_notice([RESTOCK]) == ("재입고", "다시 들어온 피규어 58,000원")


def test_notice_of_an_item_that_dropped_and_came_back() -> None:
    assert render_notice([BOTH]) == ("가격 내림 · 재입고", "둘 다인 피규어 45,000원 ▼ 5,000")


@pytest.mark.parametrize(
    ("events", "body"),
    [
        ([DROP, DROP], "가격 내림 2"),
        ([RESTOCK, RESTOCK, RESTOCK], "재입고 3"),
        ([DROP, RESTOCK], "가격 내림 1 · 재입고 1"),
        # 값도 내리고 품절도 풀린 상품은 양쪽에 다 센다.
        ([DROP, RESTOCK, BOTH], "가격 내림 2 · 재입고 2"),
    ],
)
def test_notice_of_several_items_gives_the_counts(events: list[PriceEvent], body: str) -> None:
    notice = render_notice(events)

    assert notice == ("FigureVault", body)
    # 여러 건이면 상품명과 가격은 적지 않는다.
    assert "피규어" not in notice[1]
    assert "원" not in notice[1]


@pytest.mark.parametrize("events", [[], ()])
def test_nothing_to_tell_makes_no_notice(events) -> None:
    assert render_notice(events) is None


def test_notice_takes_what_the_collection_hands_over() -> None:
    # 수집은 튜플로 넘긴다.
    assert render_notice((DROP,)) == render_notice([DROP])


def named(name: str) -> PriceEvent:
    return PriceEvent(item_id=9, name=name, price=32_900, dropped_by=2_000, restocked=False)


def test_notice_shortens_a_long_name() -> None:
    title, body = render_notice([named("가" * 200)])

    assert title == "가격 내림"
    # 상품명은 말줄임까지 60자이고, 가격은 잘리지 않는다.
    assert body == "가" * 59 + "… 32,900원 ▼ 2,000"


def test_notice_keeps_a_name_that_just_fits() -> None:
    _, body = render_notice([named("가" * 60)])

    assert body == "가" * 60 + " 32,900원 ▼ 2,000"


def test_notice_writes_a_name_as_one_line_of_plain_text() -> None:
    # 줄바꿈, 탭, 0번 글자, 색을 바꾸는 제어 문자, 글 방향을 뒤집는 문자.
    name = "첫 줄\n둘째 줄\r\n\t끝\x00\x1b[31m‮​"

    _, body = render_notice([named(name)])

    assert body == "첫 줄 둘째 줄 끝 [31m 32,900원 ▼ 2,000"
    assert all(char.isprintable() for char in body)


def test_notice_fits_the_windows_notice_even_with_wide_characters() -> None:
    # Windows는 알림의 길이를 UTF-16 단위로 센다. 그림 문자는 한 글자가 두 단위다.
    for events in ([named("\U0001f600" * 200)], [BOTH, named("\U0001f600" * 200)]):
        title, body = render_notice(events)

        assert len(title.encode("utf-16-le")) // 2 <= 63
        assert len(body.encode("utf-16-le")) // 2 <= 255


# --- 서버가 알림을 띄울지 정하는 곳 ---


def test_announce_passes_quietly_without_a_tray(client: TestClient) -> None:
    assert client.app.state.announce((DROP,)) is None


def test_announce_shows_one_notice_for_a_collection(desktop: TestClient, notices: Notices) -> None:
    desktop.app.state.announce((DROP, RESTOCK, BOTH))

    assert notices.shown == [("FigureVault", "가격 내림 2 · 재입고 2")]


def test_announce_names_the_item_when_there_is_only_one(
    desktop: TestClient, notices: Notices
) -> None:
    desktop.app.state.announce((DROP,))

    assert notices.shown == [("가격 내림", "[예약판매] 시험용 피규어 32,900원 ▼ 2,000")]


def test_announce_stays_silent_while_notices_are_off(desktop: TestClient, notices: Notices) -> None:
    patch(desktop, {"notify": False})

    desktop.app.state.announce((DROP,))

    assert notices.shown == []

    # 다시 켜면 그 뒤의 수집부터 알린다.
    patch(desktop, {"notify": True})
    desktop.app.state.announce((RESTOCK,))

    assert notices.shown == [("재입고", "다시 들어온 피규어 58,000원")]


def test_announce_has_nothing_to_show_for_no_events(desktop: TestClient, notices: Notices) -> None:
    desktop.app.state.announce(())

    assert notices.shown == []


def test_announce_uses_a_tray_that_came_up_later(client: TestClient, notices: Notices) -> None:
    client.app.state.notifier = notices

    client.app.state.announce((DROP,))

    assert len(notices.shown) == 1


def test_server_hands_its_announcer_to_the_daily_job(
    monkeypatch, settings: Settings, notices: Notices
) -> None:
    handed: dict = {}

    async def fake_job(collection, **options) -> None:
        handed.update(options)
        await asyncio.Event().wait()

    monkeypatch.setattr("figurevault.app.run_daily_collection", fake_job)
    app = create_app(settings, fetcher=FakeFetcher(), auto_collect=True, notifier=notices)

    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/health").status_code == 200
        # 수집 반복이 받은 것을 부르면 서버의 알림 설정을 거쳐 알림이 뜬다.
        handed["announce"]((DROP,))
        assert len(notices.shown) == 1

        patch(client, {"notify": False})
        handed["announce"]((DROP,))
        assert len(notices.shown) == 1


# --- 수집 반복이 알림을 부르는 때 ---


def announced_by(collection: FakeCollection, times: int, announce) -> None:
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_daily_collection(collection, sleep=Sleeps(times), announce=announce))


def test_job_announces_only_collections_with_events() -> None:
    first = (DROP, RESTOCK)
    second = (BOTH,)
    collection = FakeCollection(
        [
            CollectionRun(collected=2, events=first),
            # 수집은 했지만 알릴 변화가 없는 회차와, 수집할 것이 없던 회차.
            CollectionRun(collected=3, failed=1),
            CollectionRun(),
            CollectionRun(collected=1, events=second),
        ]
    )
    announced: list[tuple[PriceEvent, ...]] = []

    announced_by(collection, 4, announced.append)

    # 수집 한 번에 한 번 부르고, 그 수집의 변화를 모두 넘긴다.
    assert announced == [first, second]
    assert collection.calls == 4


def test_job_goes_on_when_the_notice_fails(caplog) -> None:
    collection = FakeCollection(
        [CollectionRun(collected=1, events=(DROP,)), CollectionRun(collected=1, events=(BOTH,))]
    )
    asked: list[tuple[PriceEvent, ...]] = []

    def broken(events: tuple[PriceEvent, ...]) -> None:
        asked.append(events)
        raise OSError("알림 영역이 없음")

    announced_by(collection, 3, broken)

    assert collection.calls == 3
    # 한 번 실패했다고 다음 수집의 알림을 건너뛰지 않는다.
    assert asked == [(DROP,), (BOTH,)]
    assert caplog.text.count("알림을 띄우지 못했습니다") == 2


def test_job_does_not_announce_a_collection_that_failed() -> None:
    collection = FakeCollection([RuntimeError("DB가 잠김"), CollectionRun()])
    announced: list[tuple[PriceEvent, ...]] = []

    announced_by(collection, 2, announced.append)

    assert announced == []


def test_job_runs_without_anything_to_announce_to() -> None:
    collection = FakeCollection([CollectionRun(collected=1, events=(DROP,))])

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_daily_collection(collection, sleep=Sleeps(2)))

    assert collection.calls == 2
