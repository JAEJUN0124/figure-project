"""창 없이 실행(기획서 F-07)에 쓰는 것들을 확인한다: 자동 실행, 트레이 아이콘, 기록 파일, 진입점.

실제 레지스트리와 서버는 건드리지 않는다. 레지스트리는 같은 모양의 가짜가, 서버와 브라우저는
바꿔 끼운 함수가 대신한다. 트레이 아이콘만 Windows에서 실제로 올려 본다.
"""

from __future__ import annotations

import ctypes
import importlib.util
import io
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Iterator
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import SimpleNamespace

import pytest

from figurevault import __main__ as entry
from figurevault import __version__
from figurevault.config import LOG_FILE_MAX_BYTES, Settings
from figurevault.desktop import autostart as autostart_module
from figurevault.desktop import dialogs as dialogs_module
from figurevault.desktop import tray as tray_module
from figurevault.desktop.autostart import RegistryAutostart, create_autostart, launch_command
from figurevault.desktop.logfile import log_to_file
from figurevault.desktop.tray import (
    BODY_MAX_LENGTH,
    ID_OPEN,
    ID_QUIT,
    TITLE_MAX_LENGTH,
    WINDOW_CLASS,
    TrayIcon,
    clip,
    create_tray,
)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
EXE = r"C:\Program Files\FigureVault\FigureVault.exe"
COMMAND = '"C:\\Program Files\\FigureVault\\FigureVault.exe" --background'
URL = "http://127.0.0.1:47800/"

# 아래의 막아 두기가 바꿔 끼우기 전의 진짜 함수.
SHOW_ERROR = dialogs_module.show_error


@pytest.fixture(autouse=True)
def nothing_real(monkeypatch) -> None:
    """빠뜨리고 부르더라도 서버가 뜨거나 브라우저와 오류 창이 열리지 않게 막아 둔다."""

    def refuse(*_args, **_options):
        raise AssertionError("테스트가 실제 서버, 브라우저, 오류 창을 쓰려 함")

    monkeypatch.setattr(entry.uvicorn.Server, "run", refuse)
    monkeypatch.setattr(entry.webbrowser, "open", refuse)
    monkeypatch.setattr(entry, "show_error", refuse)
    monkeypatch.setattr(dialogs_module, "show_error", refuse)


# --- 자동 실행 ---


class FakeKey:
    """열어 둔 레지스트리 키. winreg의 것처럼 with로 쓰고, 나오면 닫힌다."""

    def __init__(self, root: str, path: str, access: int) -> None:
        self.root = root
        self.path = path
        self.access = access
        self.closed = False

    def __enter__(self) -> FakeKey:
        return self

    def __exit__(self, *_exc) -> None:
        self.closed = True


class FakeRegistry:
    """표준 라이브러리의 winreg와 같은 모양. 값은 딕셔너리에 둔다.

    `keys`는 {(뿌리, 경로): {이름: (값, 형식)}}이다. 실제 것처럼 없는 키와 없는 값에는
    FileNotFoundError를, 열 때 구하지 않은 권한을 쓰면 PermissionError를 낸다.
    """

    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_QUERY_VALUE = 0x0001
    KEY_SET_VALUE = 0x0002
    KEY_READ = 0x20019
    REG_SZ = 1
    REG_EXPAND_SZ = 2
    REG_BINARY = 3
    REG_DWORD = 4

    def __init__(self, run_values: dict[str, tuple[object, int]] | None = None) -> None:
        self.keys: dict[tuple[str, str], dict[str, tuple[object, int]]] = {}
        if run_values is not None:
            self.keys[(self.HKEY_CURRENT_USER, RUN_KEY)] = dict(run_values)
        self.opened: list[FakeKey] = []

    @property
    def run(self) -> dict[str, tuple[object, int]]:
        """지금 사용자의 시작 프로그램 등록."""
        return self.keys[(self.HKEY_CURRENT_USER, RUN_KEY)]

    def OpenKey(self, root: str, path: str, reserved: int = 0, access: int = KEY_READ) -> FakeKey:
        if (root, path) not in self.keys:
            raise FileNotFoundError(2, "지정된 파일을 찾을 수 없습니다")
        return self._open(root, path, access)

    def CreateKeyEx(self, root: str, path: str, reserved: int = 0, access: int = 0) -> FakeKey:
        self.keys.setdefault((root, path), {})
        return self._open(root, path, access)

    def QueryValueEx(self, key: FakeKey, name: str) -> tuple[object, int]:
        values = self._values(key, self.KEY_QUERY_VALUE)
        if name not in values:
            raise FileNotFoundError(2, "지정된 파일을 찾을 수 없습니다")
        return values[name]

    def SetValueEx(self, key: FakeKey, name: str, reserved: int, kind: int, value: object) -> None:
        self._values(key, self.KEY_SET_VALUE)[name] = (value, kind)

    def DeleteValue(self, key: FakeKey, name: str) -> None:
        values = self._values(key, self.KEY_SET_VALUE)
        if name not in values:
            raise FileNotFoundError(2, "지정된 파일을 찾을 수 없습니다")
        del values[name]

    def _open(self, root: str, path: str, access: int) -> FakeKey:
        key = FakeKey(root, path, access)
        self.opened.append(key)
        return key

    def _values(self, key: FakeKey, needed: int) -> dict[str, tuple[object, int]]:
        if key.closed:
            raise OSError(6, "핸들이 잘못되었습니다")
        if not key.access & needed:
            raise PermissionError(5, "액세스가 거부되었습니다")
        return self.keys[(key.root, key.path)]


# 다른 프로그램이 등록해 둔 값. 건드리면 안 된다.
OTHERS = {
    "OneDrive": ('"C:\\Program Files\\Microsoft OneDrive\\OneDrive.exe" /background', 1),
    "figurevault-helper": ("C:\\Tools\\helper.exe", 1),
    "FigureVault Updater": ("C:\\Tools\\updater.exe --background", 2),
}


def autostart_on(registry: FakeRegistry, executable: str = EXE) -> RegistryAutostart:
    return RegistryAutostart(launch_command(executable), registry)


def test_launch_command_quotes_the_path_and_starts_in_the_background() -> None:
    # 경로에 공백이 있어도 한 덩어리로 읽히고, 자동으로 실행될 때는 브라우저를 열지 않는다.
    assert launch_command(EXE) == COMMAND
    assert launch_command(r"D:\FV\FigureVault.exe") == '"D:\\FV\\FigureVault.exe" --background'
    assert entry.BACKGROUND_FLAG == "--background"


def test_autostart_is_off_at_first() -> None:
    without_run_key = FakeRegistry()
    with_other_programs = FakeRegistry(OTHERS)

    assert autostart_on(without_run_key).enabled() is False
    assert autostart_on(with_other_programs).enabled() is False
    # 읽기만 해서는 아무것도 생기거나 바뀌지 않는다.
    assert without_run_key.keys == {}
    assert with_other_programs.run == OTHERS


def test_turning_autostart_on_registers_this_program() -> None:
    registry = FakeRegistry()
    autostart = autostart_on(registry)

    autostart.set(True)

    assert registry.keys == {("HKCU", RUN_KEY): {"FigureVault": (COMMAND, FakeRegistry.REG_SZ)}}
    assert autostart.enabled() is True

    # 켜져 있을 때 또 켜도 같다.
    autostart.set(True)
    assert registry.run == {"FigureVault": (COMMAND, FakeRegistry.REG_SZ)}


def test_turning_autostart_off_removes_only_its_own_value() -> None:
    registry = FakeRegistry(OTHERS)
    autostart = autostart_on(registry)

    autostart.set(True)
    assert registry.run == {**OTHERS, "FigureVault": (COMMAND, FakeRegistry.REG_SZ)}

    autostart.set(False)

    assert registry.run == OTHERS
    assert autostart.enabled() is False


@pytest.mark.parametrize("run_values", [None, {}, OTHERS], ids=["no-key", "empty", "others"])
def test_turning_autostart_off_twice_is_fine(run_values: dict | None) -> None:
    registry = FakeRegistry(run_values)
    autostart = autostart_on(registry)

    autostart.set(False)
    autostart.set(False)

    assert autostart.enabled() is False
    assert registry.keys.get(("HKCU", RUN_KEY), {}) == (run_values or {})


@pytest.mark.parametrize(
    "registered",
    [
        # 실행 파일을 옮기기 전의 경로.
        '"D:\\Old\\FigureVault.exe" --background',
        # 브라우저를 여는 실행. 이 도구가 등록한 값이 아니다.
        '"C:\\Program Files\\FigureVault\\FigureVault.exe"',
        "C:\\Program Files\\FigureVault\\FigureVault.exe --background",
        '"C:\\Program Files\\FigureVault\\FigureVault.exe" --background --tray',
        '"C:\\Program Files\\FigureVault\\Other.exe" --background',
        "",
    ],
)
def test_another_command_under_its_name_counts_as_off(registered: str) -> None:
    registry = FakeRegistry({**OTHERS, "FigureVault": (registered, FakeRegistry.REG_SZ)})
    autostart = autostart_on(registry)

    # 그 값으로는 지금의 실행 파일이 실행되지 않는다.
    assert autostart.enabled() is False

    # 다시 켜면 지금 경로로 바뀐다.
    autostart.set(True)

    assert registry.run == {**OTHERS, "FigureVault": (COMMAND, FakeRegistry.REG_SZ)}
    assert autostart.enabled() is True


def test_path_that_differs_only_in_case_counts_as_on() -> None:
    # Windows의 경로는 대소문자를 가리지 않는다.
    registered = '"c:\\program files\\FIGUREVAULT\\figurevault.EXE" --background'
    registry = FakeRegistry({"FigureVault": (registered, FakeRegistry.REG_SZ)})

    assert autostart_on(registry).enabled() is True


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        (COMMAND, FakeRegistry.REG_EXPAND_SZ),
        (COMMAND.encode("utf-16-le"), FakeRegistry.REG_BINARY),
        (1, FakeRegistry.REG_DWORD),
        (None, FakeRegistry.REG_SZ),
    ],
)
def test_value_of_another_kind_counts_as_off(value: object, kind: int) -> None:
    registry = FakeRegistry({"FigureVault": (value, kind)})
    autostart = autostart_on(registry)

    assert autostart.enabled() is False

    autostart.set(True)

    assert registry.run == {"FigureVault": (COMMAND, FakeRegistry.REG_SZ)}


def test_autostart_touches_nothing_but_the_run_key_of_this_user() -> None:
    registry = FakeRegistry(OTHERS)
    registry.keys[("HKLM", RUN_KEY)] = {"Defender": ("C:\\Windows\\defender.exe", 1)}
    autostart = autostart_on(registry)

    autostart.enabled()
    autostart.set(True)
    autostart.enabled()
    autostart.set(False)
    autostart.set(False)

    # 관리자 권한이 필요한 곳은 열지도 않는다 (기획서 9.4).
    assert {(key.root, key.path) for key in registry.opened} == {("HKCU", RUN_KEY)}
    assert all(key.closed for key in registry.opened)
    assert {key.access for key in registry.opened} <= {
        FakeRegistry.KEY_READ,
        FakeRegistry.KEY_QUERY_VALUE,
        FakeRegistry.KEY_SET_VALUE,
    }
    assert registry.keys == {
        ("HKCU", RUN_KEY): OTHERS,
        ("HKLM", RUN_KEY): {"Defender": ("C:\\Windows\\defender.exe", 1)},
    }


def test_autostart_is_not_offered_in_the_development_environment() -> None:
    # 실행 파일로 묶이지 않았으면 등록할 것이 파이썬 자체다.
    assert create_autostart() is None


@pytest.mark.parametrize(
    "running_as",
    [
        SimpleNamespace(platform="win32", executable=EXE),
        SimpleNamespace(platform="win32", frozen=False, executable=EXE),
        SimpleNamespace(platform="darwin", frozen=True, executable="/Applications/FigureVault"),
        SimpleNamespace(platform="linux", frozen=True, executable="/opt/figurevault"),
    ],
    ids=["windows-python", "windows-not-frozen", "mac-app", "linux-binary"],
)
def test_autostart_is_offered_only_to_the_windows_executable(monkeypatch, running_as) -> None:
    registry = FakeRegistry()
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(autostart_module, "sys", running_as)

    assert create_autostart() is None
    assert registry.opened == []


def test_windows_executable_registers_its_own_path(monkeypatch) -> None:
    # 진짜 winreg 대신 가짜가 불려 오게 한다. 실제 레지스트리는 건드리지 않는다.
    registry = FakeRegistry(OTHERS)
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(
        autostart_module, "sys", SimpleNamespace(platform="win32", frozen=True, executable=EXE)
    )

    autostart = create_autostart()

    assert autostart is not None
    assert autostart.enabled() is False
    autostart.set(True)
    assert registry.run == {**OTHERS, "FigureVault": (COMMAND, FakeRegistry.REG_SZ)}
    assert autostart.enabled() is True


# --- 알림 칸에 맞추기 ---


def test_clip_leaves_text_that_fits() -> None:
    assert clip("가격 내림", TITLE_MAX_LENGTH) == "가격 내림"
    assert clip("가" * 63, 63) == "가" * 63
    assert clip("", 63) == ""


def test_clip_cuts_long_text_and_marks_the_cut() -> None:
    clipped = clip("가" * 64, 63)

    assert clipped == "가" * 62 + "…"
    assert len(clip("나" * 1000, BODY_MAX_LENGTH)) == BODY_MAX_LENGTH
    # 자른 자리의 빈칸은 남기지 않는다.
    assert clip("상품 이름 끝끝", 7) == "상품 이름…"


def test_clip_replaces_control_characters_with_blanks() -> None:
    assert clip("첫 줄\n둘째 줄\r\n셋째\t줄", 63) == "첫 줄 둘째 줄  셋째 줄"
    assert clip("\n앞뒤\x00 \x1b", 63) == "앞뒤"
    # 글 방향을 뒤집는 문자 같은 보이지 않는 것도 넘기지 않는다.
    assert all(char.isprintable() for char in clip("이름\u202e\u200b\u2028끝\x7f", 63))


def test_notice_limits_are_what_windows_can_hold() -> None:
    # 알림의 제목 칸은 64자, 본문 칸은 256자이고 끝의 0이 한 자리를 쓴다.
    assert TITLE_MAX_LENGTH == 63
    assert BODY_MAX_LENGTH == 255


def test_clip_counts_the_way_windows_does() -> None:
    # Windows는 칸의 크기를 UTF-16 단위로 센다. 그림 문자는 한 글자가 두 단위를 쓴다.
    for limit in (TITLE_MAX_LENGTH, BODY_MAX_LENGTH):
        clipped = clip("\U0001f600" * 300, limit)

        assert len(clipped.encode("utf-16-le")) // 2 <= limit


# --- 트레이 아이콘 ---

# 실제 아이콘을 올리고 실제 알림을 띄우는 테스트에 붙인다. 테스트를 통째로 돌릴 때마다 사용자
# 화면에 뜨지 않게, 따로 켰을 때만 돈다.
real_tray = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("FIGUREVAULT_TEST_TRAY") != "1",
    reason=(
        "실제 아이콘과 알림이 사용자 화면에 뜬다. "
        "Windows에서 환경 변수 FIGUREVAULT_TEST_TRAY=1을 주었을 때만 돈다"
    ),
)

WM_CLOSE = 0x0010
WM_ENDSESSION = 0x0016
WM_COMMAND = 0x0111


class Clicks:
    """아이콘이 불러 준 것. 아이콘 스레드에서 불리므로 Event로 기다린다."""

    def __init__(self) -> None:
        self.opened = threading.Event()
        self.quit = threading.Event()
        # 끄라고 알려 온 횟수.
        self.quits = 0

    def on_quit(self) -> None:
        self.quits += 1
        self.quit.set()


def wait_until(condition: Callable[[], bool], seconds: float = 3.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def tray_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == "figurevault-tray"]


def windows_api():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    return user32


def own_tray_window() -> int | None:
    """이 프로세스가 만든 아이콘 창.

    창 종류의 이름만으로 찾으면 사용자가 켜 둔 FigureVault의 창이 잡힐 수 있다. 거기에
    `종료`를 부치면 그 프로그램이 꺼지므로, 이 프로세스의 창인지 꼭 확인한다.
    """
    user32 = windows_api()
    found = None
    while True:
        found = user32.FindWindowExW(None, found, WINDOW_CLASS, None)
        if not found:
            return None
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(found, ctypes.byref(owner))
        if owner.value == os.getpid():
            return found


def post(message: int, wparam: int, lparam: int = 0) -> None:
    """아이콘 창에 메시지를 부친다. 메뉴에서 고르거나 아이콘을 누른 것과 같다."""
    window = own_tray_window()
    assert window is not None
    assert windows_api().PostMessageW(window, message, wparam, lparam)


@pytest.fixture
def tray_icon() -> Iterator[tuple[TrayIcon, Clicks]]:
    clicks = Clicks()
    icon = TrayIcon(on_open=clicks.opened.set, on_quit=clicks.on_quit)
    try:
        yield icon, clicks
    finally:
        icon.stop()
        # 다음 테스트가 같은 이름의 창을 다시 만들기 전에 끝나 있어야 한다.
        wait_until(lambda: not tray_threads())


def raise_icon(icon: TrayIcon) -> None:
    """아이콘을 올린다. 알림 영역이 없는 환경(원격 실행, 검사용 서버)에서는 건너뛴다."""
    shown = icon.start()
    assert isinstance(shown, bool)
    if not shown:
        pytest.skip("알림 영역에 아이콘을 올릴 수 없는 환경")


def test_tray_that_was_never_started_does_nothing() -> None:
    clicks = Clicks()
    icon = TrayIcon(on_open=clicks.opened.set, on_quit=clicks.on_quit)

    assert icon.shown is False
    # 아이콘이 없으면 알림은 조용히 버려지고, 내릴 것도 없다.
    icon.notify("제목", "본문")
    icon.stop()
    icon.stop()

    assert tray_threads() == []
    assert clicks.quits == 0


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_tray_is_made_only_on_windows(monkeypatch, platform: str) -> None:
    monkeypatch.setattr(tray_module, "sys", SimpleNamespace(platform=platform))

    assert create_tray(on_open=lambda: None, on_quit=lambda: None) is None


def test_tray_is_made_but_not_shown_until_started(monkeypatch) -> None:
    monkeypatch.setattr(tray_module, "sys", SimpleNamespace(platform="win32"))

    icon = create_tray(on_open=lambda: None, on_quit=lambda: None)

    assert isinstance(icon, TrayIcon)
    assert icon.shown is False
    assert tray_threads() == []


@real_tray
def test_tray_start_tells_whether_the_icon_came_up(tray_icon: tuple[TrayIcon, Clicks]) -> None:
    icon, clicks = tray_icon

    shown = icon.start()

    # 올리지 못해도 예외를 내지 않는다. 프로그램은 그대로 돈다.
    assert isinstance(shown, bool)
    assert icon.shown is shown
    # 두 번 올려도 아이콘은 하나다.
    assert icon.start() is shown
    assert len(tray_threads()) <= 1
    if shown:
        assert own_tray_window() is not None
    assert not clicks.opened.is_set()
    assert clicks.quits == 0


@real_tray
def test_quit_from_the_menu_calls_back_once_and_takes_the_icon_down(
    tray_icon: tuple[TrayIcon, Clicks],
) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    post(WM_COMMAND, ID_QUIT)

    assert clicks.quit.wait(3.0)
    assert wait_until(lambda: not tray_threads())
    assert icon.shown is False
    assert own_tray_window() is None
    assert not clicks.opened.is_set()
    # 이미 내려간 뒤에 내려도 된다.
    icon.stop()
    # 창이 닫히면서, 또 그 뒤에 내리면서 한 번 더 알리지 않는다.
    assert clicks.quits == 1


@real_tray
def test_open_from_the_menu_calls_back_and_keeps_the_icon(
    tray_icon: tuple[TrayIcon, Clicks],
) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    post(WM_COMMAND, ID_OPEN)

    assert clicks.opened.wait(3.0)
    assert clicks.quits == 0
    assert icon.shown is True
    assert len(tray_threads()) == 1


@real_tray
def test_click_on_the_icon_opens_the_screen(tray_icon: tuple[TrayIcon, Clicks]) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    # 알림 영역이 아이콘을 왼쪽 단추로 눌렀다고 알려 오는 메시지.
    post(tray_module._WM_TRAY, 0, tray_module._WM_LBUTTONUP)

    assert clicks.opened.wait(3.0)
    assert clicks.quits == 0


@real_tray
def test_taking_the_tray_down_does_not_ask_the_program_to_quit(
    tray_icon: tuple[TrayIcon, Clicks],
) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    icon.stop()

    assert wait_until(lambda: not tray_threads())
    assert icon.shown is False
    assert own_tray_window() is None

    # 두 번 내려도 된다.
    icon.stop()
    # 프로그램이 스스로 내린 것이다. `종료`를 고른 것으로 치지 않는다.
    assert clicks.quits == 0


@real_tray
def test_window_closed_from_outside_asks_the_program_to_quit_once(
    tray_icon: tuple[TrayIcon, Clicks],
) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    # 다른 프로그램이 닫으라고 보낸 경우. 아이콘만 사라지고 서버가 남으면 끌 수단이 없다.
    post(WM_CLOSE, 0)

    assert clicks.quit.wait(3.0)
    assert wait_until(lambda: not tray_threads())
    assert icon.shown is False
    assert own_tray_window() is None
    icon.stop()
    assert clicks.quits == 1


@real_tray
def test_end_of_the_session_asks_the_program_to_quit_once(
    tray_icon: tuple[TrayIcon, Clicks],
) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    # 로그오프하거나 PC를 끌 때 오는 메시지. wParam이 1이면 정말 끝난다는 뜻이다.
    post(WM_ENDSESSION, 1)

    assert clicks.quit.wait(3.0)
    # 그 뒤에 창이 닫혀도 다시 알리지 않는다.
    post(WM_CLOSE, 0)
    assert wait_until(lambda: not tray_threads())
    assert clicks.quits == 1


@real_tray
def test_session_that_does_not_end_after_all_changes_nothing(
    tray_icon: tuple[TrayIcon, Clicks],
) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    # 끝내려다 만 경우(wParam 0). 뒤따라 부친 `열기`가 처리됐으면 이것도 처리된 뒤다.
    post(WM_ENDSESSION, 0)
    post(WM_COMMAND, ID_OPEN)

    assert clicks.opened.wait(3.0)
    assert clicks.quits == 0
    assert icon.shown is True


@real_tray
def test_notice_is_shown_without_an_error(tray_icon: tuple[TrayIcon, Clicks], caplog) -> None:
    icon, clicks = tray_icon
    raise_icon(icon)

    # 실제 알림이 화면에 뜬다. 이 파일에서 알림을 띄우는 곳은 여기 한 군데뿐이다.
    icon.notify("FigureVault 테스트", "자동 테스트가 띄운 알림입니다")
    # 부친 순서대로 처리되므로, 내려갈 때는 알림을 이미 띄운 뒤다.
    icon.stop()

    assert wait_until(lambda: not tray_threads())
    assert "알림 영역 아이콘" not in caplog.text
    assert clicks.quits == 0
    # 내려간 뒤의 알림은 조용히 버려진다.
    icon.notify("FigureVault 테스트", "이 알림은 뜨지 않습니다")


# --- 오류 창 ---


def test_error_window_is_only_for_windows(monkeypatch) -> None:
    monkeypatch.setattr(dialogs_module, "sys", SimpleNamespace(platform="linux"))

    # 다른 OS에서는 아무 일도 하지 않는다. Windows의 기능을 부르지도 않는다.
    assert SHOW_ERROR("시작할 수 없습니다") is None


# --- 기록 파일 ---


# 도구의 기록과 서버(uvicorn)의 기록. 진입점과 기록 파일이 설정을 바꾸는 것들이다.
TOOL_LOGGERS = ("figurevault", "uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture
def tool_loggers() -> Iterator[None]:
    """기록 설정을 비워 두었다가, 끝나면 테스트가 붙인 처리기를 닫고 원래대로 되돌린다.

    파일 처리기를 닫지 않으면 Windows에서 임시 폴더를 지우지 못한다. 앞선 테스트가 남긴
    처리기가 있어도 이 테스트의 기록이 그리로 새지 않게 시작할 때 떼어 둔다.
    """
    loggers = [logging.getLogger(name) for name in TOOL_LOGGERS]
    saved = [(logger, list(logger.handlers), logger.level, logger.propagate) for logger in loggers]
    for logger in loggers:
        logger.handlers.clear()
        # 앞선 테스트가 끊어 두었더라도 이 테스트의 기록은 caplog에 닿게 한다.
        logger.propagate = True
    try:
        yield
    finally:
        for logger, handlers, level, propagate in saved:
            for handler in list(logger.handlers):
                logger.removeHandler(handler)
                handler.close()
            for handler in handlers:
                logger.addHandler(handler)
            logger.setLevel(level)
            logger.propagate = propagate


def file_handlers(name: str) -> list[RotatingFileHandler]:
    handlers = logging.getLogger(name).handlers
    return [handler for handler in handlers if isinstance(handler, RotatingFileHandler)]


def test_tool_log_goes_to_the_file(tmp_path: Path, tool_loggers: None) -> None:
    # 데이터 폴더가 아직 없어도 만든다.
    path = tmp_path / "data" / "figurevault.log"

    log_to_file(path)
    logging.getLogger("figurevault").info("수집: 성공 %d건, 실패 %d건", 2, 1)
    logging.getLogger("figurevault").error("처리하지 못한 오류")
    # 서버(uvicorn)가 남기는 기록도 같은 파일에 간다.
    logging.getLogger("uvicorn.error").info("Uvicorn running")

    lines = path.read_text(encoding="utf-8").splitlines()
    stamp = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"
    assert re.fullmatch(f"{stamp} INFO 수집: 성공 2건, 실패 1건", lines[0])
    assert re.fullmatch(f"{stamp} ERROR 처리하지 못한 오류", lines[1])
    assert re.fullmatch(f"{stamp} INFO Uvicorn running", lines[2])
    assert len(lines) == 3


def test_logging_to_the_file_twice_does_not_write_twice(tmp_path: Path, tool_loggers: None) -> None:
    path = tmp_path / "figurevault.log"

    log_to_file(path)
    log_to_file(path)

    assert len(file_handlers("figurevault")) == 1
    assert len(file_handlers("uvicorn")) == 1
    logging.getLogger("figurevault").info("한 번만")
    assert path.read_text(encoding="utf-8").count("한 번만") == 1


def test_log_file_is_reused_within_its_size_limit(tmp_path: Path, tool_loggers: None) -> None:
    path = tmp_path / "figurevault.log"
    log_to_file(path)
    logger = logging.getLogger("figurevault")

    # 한도의 세 배쯤을 적는다.
    line = "가" * 300
    for _ in range(3 * LOG_FILE_MAX_BYTES // len(line.encode()) + 1):
        logger.info(line)

    # 파일은 한도에서 돌려 쓰고, 지난 것은 하나만 남긴다.
    assert sorted(file.name for file in tmp_path.iterdir()) == [
        "figurevault.log",
        "figurevault.log.1",
    ]
    # 표준 라이브러리는 넘겼는지를 글자 수로 어림하므로 한 줄만큼은 넘을 수 있다.
    roomy = LOG_FILE_MAX_BYTES + 2 * len(line.encode())
    assert all(file.stat().st_size <= roomy for file in tmp_path.iterdir())


# --- 진입점 ---


class FakeTray:
    def __init__(self, seen: Launch, on_open: Callable[[], None], on_quit: Callable[[], None]):
        self._seen = seen
        self.on_open = on_open
        self.on_quit = on_quit
        self.shown = False
        self.notices: list[tuple[str, str, Callable[[], None] | None]] = []

    def start(self) -> bool:
        self._seen.events.append("아이콘 올림")
        self.shown = bool(self._seen.tray_shows)
        return self.shown

    def notify(self, title: str, body: str, on_click: Callable[[], None] | None = None) -> None:
        self.notices.append((title, body, on_click))

    def stop(self) -> None:
        self._seen.events.append("아이콘 내림")


class Launch:
    """진입점이 건드리는 바깥 것을 대신하고, 무엇을 하려 했는지 적어 둔다."""

    def __init__(self) -> None:
        self.port = entry.PORT_FREE
        # 글자를 찍을 실행 창이 있는지.
        self.console = True
        # 트레이 아이콘이 올라가는지. None이면 트레이를 만들 수 없는 OS다.
        self.tray_shows: bool | None = True
        self.server_error: Exception | None = None
        # 기록 파일을 열 때 날 오류.
        self.log_error: Exception | None = None
        self.events: list[str] = []
        self.servers: list = []
        self.opened: list[str] = []
        self.waits: list[float] = []
        self.errors: list[str] = []
        self.log_files: list[Path] = []
        self.trays: list[FakeTray] = []

    @property
    def app(self):
        [server] = self.servers
        return server.config.app

    def probe_port(self, _settings: Settings) -> str:
        self.events.append("포트 확인")
        return self.port

    def log_to_file(self, path: Path) -> None:
        self.events.append("기록 파일")
        if self.log_error is not None:
            raise self.log_error
        self.log_files.append(path)

    def run_server(self, server, **_options) -> None:
        self.servers.append(server)
        self.events.append("서버")
        if self.server_error is not None:
            raise self.server_error

    def timer(self, interval: float, function: Callable, args: tuple = ()):
        # 기다리지 않고 바로 부른다. 얼마를 기다리려 했는지만 적어 둔다.
        self.waits.append(interval)
        return SimpleNamespace(start=lambda: function(*args))

    def create_tray(self, *, on_open: Callable[[], None], on_quit: Callable[[], None]):
        if self.tray_shows is None:
            return None
        tray = FakeTray(self, on_open, on_quit)
        self.trays.append(tray)
        return tray


@pytest.fixture
def launch(monkeypatch, settings: Settings, tool_loggers: None) -> Iterator[Launch]:
    """진입점을 불러 볼 자리. 서버가 실행 창에 맞춰 바꾼 기록 설정은 `tool_loggers`가 되돌린다."""
    seen = Launch()
    monkeypatch.setattr(entry, "load_settings", lambda: settings)
    monkeypatch.setattr(entry, "probe_port", seen.probe_port)
    # 서버를 실제로 띄우지 않는다. 띄우려던 서버만 받아 둔다.
    monkeypatch.setattr(
        entry.uvicorn.Server, "run", lambda server, **options: seen.run_server(server, **options)
    )
    monkeypatch.setattr(entry.webbrowser, "open", lambda url: seen.opened.append(url))
    monkeypatch.setattr(entry.threading, "Timer", seen.timer)
    monkeypatch.setattr(entry, "has_console", lambda: seen.console)
    monkeypatch.setattr(entry, "show_error", seen.errors.append)
    monkeypatch.setattr(entry, "log_to_file", seen.log_to_file)
    monkeypatch.setattr(entry, "show_tool_log", lambda: seen.events.append("실행 창에 기록"))
    monkeypatch.setattr(entry, "create_tray", seen.create_tray)
    try:
        yield seen
    finally:
        for server in seen.servers:
            server.config.app.state.engine.dispose()


# 실행 창이 없는 것으로 다루는 실행: (인자, 실행 창이 있어 보이는지).
# 실행 파일은 `--tray`로 뜬다. 다른 프로그램이 출력을 받아 가며 띄우면 실행 창이 있는 것처럼
# 보이지만 사용자가 볼 창은 없으므로 똑같이 다룬다.
WINDOWED = [
    pytest.param(["--tray", "--background"], True, id="tray-with-output"),
    pytest.param(["--tray", "--background"], False, id="tray"),
    pytest.param(["--tray"], True, id="tray-opening-the-browser"),
    pytest.param(["--background"], False, id="no-console"),
]


def test_start_serves_on_this_pc_only_and_opens_the_browser(launch: Launch) -> None:
    assert entry.main([]) == 0

    [server] = launch.servers
    assert (server.config.host, server.config.port) == ("127.0.0.1", 47800)
    assert launch.app.state.auto_collect is True
    # 서버가 뜰 틈을 두고 화면을 연다.
    assert launch.opened == [URL]
    assert launch.waits == [1.0]
    assert launch.errors == []
    assert launch.events == ["포트 확인", "실행 창에 기록", "서버"]


@pytest.mark.parametrize(
    "arguments", [["--background"], ["--no-browser"], ["--tray", "--background"]]
)
def test_start_in_the_background_does_not_open_the_browser(
    launch: Launch, arguments: list[str]
) -> None:
    assert entry.main(arguments) == 0

    # 로그인할 때 자동으로 실행된 것이다. 서버와 수집은 그대로 돈다.
    assert len(launch.servers) == 1
    assert launch.opened == []
    assert launch.waits == []


@pytest.mark.parametrize("arguments", [[], ["--tray"]])
def test_second_start_only_opens_the_browser(launch: Launch, arguments: list[str]) -> None:
    launch.port = entry.PORT_OURS

    assert entry.main(arguments) == 0

    # 새로 띄우지 않고 이미 떠 있는 화면만 연다 (기획서 9.2).
    assert launch.servers == []
    assert launch.trays == []
    assert launch.opened == [URL]
    assert launch.errors == []


@pytest.mark.parametrize(
    "arguments", [["--background"], ["--no-browser"], ["--tray", "--background"]]
)
def test_second_start_in_the_background_does_nothing(launch: Launch, arguments: list[str]) -> None:
    launch.port = entry.PORT_OURS

    assert entry.main(arguments) == 0

    assert launch.servers == []
    assert launch.opened == []
    assert launch.errors == []


@pytest.mark.parametrize("arguments", [[], ["--background"], ["--no-browser"]])
def test_port_held_by_another_program_stops_the_start(
    launch: Launch, capsys, arguments: list[str]
) -> None:
    launch.port = entry.PORT_OTHER

    assert entry.main(arguments) == 1

    # 다른 포트로 옮기지 않는다. 브라우저도 열지 않는다.
    assert launch.servers == []
    assert launch.trays == []
    assert launch.opened == []
    assert "47800" in capsys.readouterr().err
    # 실행 창이 있으면 거기에 적은 것으로 충분하다.
    assert launch.errors == []
    assert launch.log_files == []


@pytest.mark.parametrize(("arguments", "console"), WINDOWED)
def test_port_held_by_another_program_is_told_in_a_window_and_noted(
    launch: Launch, settings: Settings, caplog, arguments: list[str], console: bool
) -> None:
    launch.port = entry.PORT_OTHER
    launch.console = console

    assert entry.main(arguments) == 1

    assert launch.servers == []
    assert launch.trays == []
    assert launch.opened == []
    [message] = launch.errors
    assert "47800" in message
    assert "FigureVault" in message
    # 시작하지 못한 이유도 남도록 포트를 확인하기 전에 기록 파일을 연결한다 (기획서 F-07).
    assert launch.events == ["기록 파일", "포트 확인"]
    assert launch.log_files == [settings.log_path]
    [record] = [record for record in caplog.records if record.name == "figurevault"]
    assert record.levelno == logging.ERROR
    assert "47800" in record.getMessage()
    # 기록 파일에는 한 줄로 적는다.
    assert "\n" not in record.getMessage()


def test_reason_for_not_starting_is_left_in_the_log_file(
    monkeypatch, launch: Launch, settings: Settings
) -> None:
    launch.port = entry.PORT_OTHER
    launch.console = False
    # 이 테스트만 기록 파일을 실제로 쓴다.
    monkeypatch.setattr(entry, "log_to_file", log_to_file)

    assert entry.main(["--tray"]) == 1

    # 실행 창이 없으면 시작하지 못한 이유도 기록 파일에 남긴다 (기획서 F-07).
    assert settings.log_path.is_file()
    assert "47800" in settings.log_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(("arguments", "console"), WINDOWED)
def test_start_without_a_window_to_print_in_logs_to_the_file(
    launch: Launch, settings: Settings, arguments: list[str], console: bool
) -> None:
    launch.console = console

    assert entry.main(arguments) == 0

    # 기록 파일은 데이터 폴더에 둔다.
    assert launch.log_files == [settings.data_dir / "figurevault.log"]
    assert settings.data_dir.is_dir()
    assert launch.events[:2] == ["기록 파일", "포트 확인"]
    assert "실행 창에 기록" not in launch.events
    [server] = launch.servers
    # 없는 실행 창에 쓰려는 서버의 기본 기록 설정을 쓰지 않고, 요청 기록도 남기지 않는다.
    assert server.config.log_config is None
    assert server.config.access_log is False


@pytest.mark.parametrize("arguments", [[], ["--tray"]])
def test_second_start_without_a_window_still_opens_the_browser(
    launch: Launch, settings: Settings, arguments: list[str]
) -> None:
    launch.port = entry.PORT_OURS
    launch.console = False

    assert entry.main(arguments) == 0

    assert launch.opened == [URL]
    assert launch.servers == []
    assert launch.errors == []
    assert launch.events == ["기록 파일", "포트 확인"]


def test_start_with_a_console_logs_to_the_console(launch: Launch) -> None:
    assert entry.main(["--no-browser"]) == 0

    assert launch.log_files == []
    assert "기록 파일" not in launch.events
    assert launch.events.count("실행 창에 기록") == 1
    [server] = launch.servers
    assert server.config.log_config is not None
    assert server.config.access_log is True


@pytest.mark.parametrize(
    "failure", [PermissionError(13, "쓸 수 없음"), OSError(28, "디스크가 가득 참")]
)
def test_start_goes_on_when_the_log_file_cannot_be_opened(launch: Launch, failure: OSError) -> None:
    launch.log_error = failure

    # 기록을 남기지 못한다고 시작을 그만두지는 않는다.
    assert entry.main(["--tray", "--background"]) == 0

    assert launch.log_files == []
    assert launch.events == ["기록 파일", "포트 확인", "아이콘 올림", "서버", "아이콘 내림"]
    assert launch.app.state.auto_collect is True
    assert launch.errors == []


def blocked_data_dir(tmp_path: Path) -> Settings:
    """데이터 폴더를 만들 수 없는 설정. 폴더가 들어갈 자리에 파일이 있다."""
    in_the_way = tmp_path / "in-the-way"
    in_the_way.write_text("폴더가 아님", encoding="utf-8")
    return Settings(data_dir=in_the_way / "data", static_dir=tmp_path / "static")


def test_port_held_is_still_told_when_the_data_folder_cannot_be_made(
    monkeypatch, launch: Launch, tmp_path: Path
) -> None:
    monkeypatch.setattr(entry, "load_settings", lambda: blocked_data_dir(tmp_path))
    launch.port = entry.PORT_OTHER

    assert entry.main(["--tray", "--background"]) == 1

    # 기록 파일은 열지 못했어도 창으로는 알린다.
    assert launch.log_files == []
    [message] = launch.errors
    assert "47800" in message


def test_second_start_still_opens_the_browser_when_the_data_folder_cannot_be_made(
    monkeypatch, launch: Launch, tmp_path: Path
) -> None:
    monkeypatch.setattr(entry, "load_settings", lambda: blocked_data_dir(tmp_path))
    launch.port = entry.PORT_OURS

    assert entry.main(["--tray"]) == 0

    assert launch.opened == [URL]
    assert launch.errors == []


def start_lines(caplog) -> list[str]:
    """기록 파일의 첫 줄로 남기는, 언제 어느 버전이 떴는지 적은 줄."""
    messages = [record.getMessage() for record in caplog.records if record.name == "figurevault"]
    return [message for message in messages if "시작" in message]


@pytest.mark.parametrize(
    ("arguments", "console", "tray_shows", "icon"),
    [
        pytest.param(["--tray", "--background"], True, True, "있음", id="icon-up"),
        pytest.param(["--tray", "--background"], False, True, "있음", id="icon-up-no-output"),
        pytest.param(["--tray", "--background"], True, False, "없음", id="icon-not-up"),
        pytest.param(["--tray", "--background"], True, None, "없음", id="no-tray-here"),
        pytest.param(["--background"], False, True, "없음", id="tray-not-asked"),
    ],
)
def test_start_without_a_window_notes_the_version_and_the_icon(
    launch: Launch,
    caplog,
    arguments: list[str],
    console: bool,
    tray_shows: bool | None,
    icon: str,
) -> None:
    caplog.set_level(logging.INFO, logger="figurevault")
    launch.console = console
    launch.tray_shows = tray_shows

    assert entry.main(arguments) == 0

    assert start_lines(caplog) == [f"FigureVault {__version__} 시작 (알림 영역 아이콘 {icon})"]
    assert __version__ == "0.2.0"


def test_start_with_a_console_leaves_no_start_line(launch: Launch, caplog) -> None:
    caplog.set_level(logging.INFO, logger="figurevault")

    assert entry.main(["--no-browser"]) == 0

    # 실행 창에 이미 찍었다.
    assert start_lines(caplog) == []


def test_tray_start_brings_notices_and_goes_down_after_the_server(launch: Launch) -> None:
    assert entry.main(["--tray", "--background"]) == 0

    [tray] = launch.trays
    assert launch.events == ["기록 파일", "포트 확인", "아이콘 올림", "서버", "아이콘 내림"]

    # 서버가 알림을 띄우면 아이콘으로 가고, 알림을 누르면 통계 화면이 열린다.
    notifier = launch.app.state.notifier
    assert notifier is not None
    notifier("가격 내림", "시험용 피규어 32,900원 ▼ 2,000")
    [(title, body, on_click)] = tray.notices
    assert (title, body) == ("가격 내림", "시험용 피규어 32,900원 ▼ 2,000")
    assert launch.opened == []
    on_click()
    assert launch.opened == [f"{URL}stats"]

    # 아이콘을 누르거나 `열기`를 고르면 화면이 열린다.
    tray.on_open()
    assert launch.opened == [f"{URL}stats", URL]

    # `종료`를 고르면 서버가 하던 일을 마치고 내려간다.
    [server] = launch.servers
    assert server.should_exit is False
    tray.on_quit()
    assert server.should_exit is True


def test_tray_goes_down_even_when_the_server_fails(launch: Launch) -> None:
    launch.server_error = RuntimeError("서버가 멈춤")

    with pytest.raises(RuntimeError, match="서버가 멈춤"):
        entry.main(["--tray", "--background"])

    assert launch.events[-2:] == ["서버", "아이콘 내림"]


def test_tray_that_is_not_up_yet_still_gets_the_notices(launch: Launch) -> None:
    launch.tray_shows = False

    # 알림 영역이 없는 세션에서도 서버와 수집은 그대로 돈다.
    assert entry.main(["--tray", "--background"]) == 0

    assert len(launch.servers) == 1
    assert launch.app.state.auto_collect is True
    # 아이콘은 나중에 올라올 수 있다. 없는 동안의 알림은 아이콘 쪽이 스스로 버린다.
    [tray] = launch.trays
    notifier = launch.app.state.notifier
    assert notifier is not None
    notifier("재입고", "시험용 피규어 58,000원")
    assert [(title, body) for title, body, _ in tray.notices] == [
        ("재입고", "시험용 피규어 58,000원")
    ]
    assert launch.events[-1] == "아이콘 내림"


def test_system_without_a_tray_still_serves(launch: Launch) -> None:
    launch.tray_shows = None

    assert entry.main(["--tray", "--background"]) == 0

    assert len(launch.servers) == 1
    # 트레이를 만들 수 없는 OS에서만 알림을 쓸 수 없다.
    assert launch.app.state.notifier is None
    assert "아이콘 내림" not in launch.events


def test_no_tray_unless_asked(launch: Launch) -> None:
    # 개발 환경에서 `python -m figurevault`로 띄울 때는 실행 창에서 돈다.
    assert entry.main(["--no-browser"]) == 0

    assert launch.trays == []
    assert launch.app.state.notifier is None


def test_server_gets_the_autostart_of_this_run(monkeypatch, launch: Launch) -> None:
    assert entry.main(["--no-browser"]) == 0
    # 개발 환경에는 등록할 실행 파일이 없다.
    assert launch.app.state.autostart is None

    registry = FakeRegistry()
    monkeypatch.setattr(entry, "create_autostart", lambda: autostart_on(registry))

    assert entry.main(["--tray", "--background"]) == 0

    autostart = launch.servers[-1].config.app.state.autostart
    assert autostart.enabled() is False
    autostart.set(True)
    assert registry.run == {"FigureVault": (COMMAND, FakeRegistry.REG_SZ)}


@pytest.mark.parametrize(
    ("stdout", "stderr", "expected"),
    [(sys.stdout, sys.stderr, True), (None, None, False), (None, sys.stderr, False)],
    ids=["console", "windowed", "half"],
)
def test_console_is_missing_when_there_is_nowhere_to_print(
    monkeypatch, stdout, stderr, expected: bool
) -> None:
    # 실행 창 없이 묶은 실행 파일에서는 출력이 None이다.
    monkeypatch.setattr(entry, "sys", SimpleNamespace(stdout=stdout, stderr=stderr))

    assert entry.has_console() is expected


# --- 실행 파일의 진입점 (packaging/launcher.py) ---

LAUNCHER = Path(__file__).resolve().parents[2] / "packaging" / "launcher.py"
COULD_NOT_START = "FigureVault를 시작하지 못했습니다."


class Packaged:
    """묶인 실행 파일이 뜨는 자리. 진입점과 오류 창은 가짜이고, 무엇을 받았는지 적어 둔다."""

    def __init__(self, module) -> None:
        self.module = module
        # 진입점이 돌려줄 값이나 낼 오류.
        self.outcome: int | Exception = 0
        self.arguments: list[list[str]] = []
        self.windows: list[str] = []
        self.window_error: Exception | None = None

    def main(self, arguments: list[str]) -> int:
        self.arguments.append(arguments)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def show_error(self, text: str) -> None:
        self.windows.append(text)
        if self.window_error is not None:
            raise self.window_error

    def run_as(self, platform: str, *arguments: str, console: bool = False) -> int:
        """그 OS에서 그 인자로 뜬 것처럼 돌린다. `console`은 출력을 받을 곳이 있는지다."""
        output = io.StringIO() if console else None
        self.module.sys = SimpleNamespace(
            platform=platform,
            argv=["FigureVault.exe", *arguments],
            stdout=output,
            stderr=output,
            stdin=None,
        )
        return self.module.run()


@pytest.fixture
def packaged(monkeypatch, settings: Settings) -> Packaged:
    if not LAUNCHER.is_file():
        pytest.skip("packaging 폴더가 없는 환경")
    spec = importlib.util.spec_from_file_location("figurevault_launcher_under_test", LAUNCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    seen = Packaged(module)
    monkeypatch.setattr(entry, "main", seen.main)
    monkeypatch.setattr(dialogs_module, "show_error", seen.show_error)
    # 실제 데이터 폴더의 기록 파일에 쓰지 않게 한다.
    monkeypatch.setattr("figurevault.config.load_settings", lambda: settings)
    return seen


def test_windows_executable_always_starts_with_the_tray(packaged: Packaged) -> None:
    assert packaged.run_as("win32") == 0
    assert packaged.run_as("win32", "--background") == 0
    # 다른 OS에는 트레이가 없다.
    assert packaged.run_as("darwin", "--no-browser") == 0

    assert packaged.arguments == [["--tray"], ["--tray", "--background"], ["--no-browser"]]
    assert packaged.windows == []


def test_executable_hands_back_what_the_entry_point_returned(packaged: Packaged) -> None:
    # 포트를 다른 프로그램이 쓰는 경우 등. 이유는 진입점이 이미 알렸다.
    packaged.outcome = 1

    assert packaged.run_as("win32", console=True) == 1

    assert packaged.windows == []


@pytest.mark.parametrize("console", [False, True], ids=["no-output", "output-inherited"])
def test_executable_that_fails_to_start_notes_why_and_tells_in_a_window(
    packaged: Packaged, settings: Settings, console: bool
) -> None:
    packaged.outcome = RuntimeError("DB를 열 수 없음")

    # Windows에서는 출력을 물려받아 떴더라도 사용자가 볼 창은 없는 것으로 본다.
    assert packaged.run_as("win32", "--background", console=console) == 1

    noted = settings.log_path.read_text(encoding="utf-8")
    assert "RuntimeError: DB를 열 수 없음" in noted
    [window] = packaged.windows
    assert window == f"{COULD_NOT_START}\n자세한 내용: {settings.log_path}"
    # 자세한 내용은 기록 파일에만 둔다.
    assert "DB를 열 수 없음" not in window


def test_window_is_shown_even_when_the_reason_cannot_be_noted(
    monkeypatch, packaged: Packaged
) -> None:
    def no_settings() -> Settings:
        raise PermissionError(13, "데이터 폴더를 쓸 수 없음")

    monkeypatch.setattr("figurevault.config.load_settings", no_settings)
    packaged.outcome = RuntimeError("DB를 열 수 없음")

    assert packaged.run_as("win32") == 1

    assert packaged.windows == [COULD_NOT_START]


def test_reason_is_noted_even_when_the_window_cannot_be_shown(
    packaged: Packaged, settings: Settings
) -> None:
    packaged.outcome = RuntimeError("DB를 열 수 없음")
    packaged.window_error = OSError("창을 띄울 수 없음")

    assert packaged.run_as("win32") == 1

    assert "RuntimeError: DB를 열 수 없음" in settings.log_path.read_text(encoding="utf-8")


def test_failure_with_a_console_elsewhere_stays_in_the_console(
    packaged: Packaged, settings: Settings
) -> None:
    packaged.outcome = RuntimeError("DB를 열 수 없음")

    # 실행 창이 있는 다른 OS에서는 거기에 찍은 것으로 충분하다.
    assert packaged.run_as("darwin", console=True) == 1

    assert "RuntimeError: DB를 열 수 없음" in packaged.module.sys.stderr.getvalue()
    assert packaged.windows == []
    assert not settings.log_path.exists()
