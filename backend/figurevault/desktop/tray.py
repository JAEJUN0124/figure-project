"""Windows 알림 영역의 아이콘과 알림 (기획서 F-07).

실행 창 없이 뜬 실행 파일이 켜져 있다는 것을 보여 주고, 화면을 열거나 끄는 수단이 된다.
라이브러리를 더 넣지 않고 Windows의 기능(Shell_NotifyIcon)을 직접 부른다 (기획서 9.5).

창과 아이콘은 한 스레드에서 만들고 그 스레드가 메시지를 돈다. 다른 스레드(서버, 수집)는
`notify`와 `stop`으로만 말을 걸고, 이 둘은 메시지를 부쳐 아이콘 스레드가 처리하게 한다.
"""

from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from figurevault import APP_NAME

logger = logging.getLogger("figurevault")

ICON_PATH = Path(__file__).resolve().parent / "figurevault.ico"

# 실행 확인 스크립트(packaging/smoke_test.py)가 이 이름과 번호로 `종료`를 누른 것과 같은
# 메시지를 보낸다. 바꾸면 그쪽도 함께 바꾼다.
WINDOW_CLASS = "FigureVaultTray"
ID_OPEN = 1
ID_QUIT = 2

MENU_OPEN = "열기"
MENU_QUIT = "종료"

# 알림에 적을 수 있는 길이(끝의 0을 빼고). Windows가 정한 칸 크기다.
TITLE_MAX_LENGTH = 63
BODY_MAX_LENGTH = 255
_TIP_MAX_LENGTH = 127

_START_TIMEOUT_SECONDS = 5.0
# 아이콘을 올리지 못했을 때 다시 올려 보는 간격과 횟수. 로그인 직후에는 작업 표시줄이 바빠
# 첫 시도가 실패하는 일이 있다.
_RETRY_TIMER_ID = 1
_RETRY_INTERVAL_MS = 5000
_RETRY_LIMIT = 24
_STOP_TIMEOUT_SECONDS = 3.0

_WM_NULL = 0x0000
_WM_DESTROY = 0x0002
_WM_CLOSE = 0x0010
_WM_CONTEXTMENU = 0x007B
_WM_ENDSESSION = 0x0016
_WM_COMMAND = 0x0111
_WM_TIMER = 0x0113
_WM_LBUTTONUP = 0x0202
_WM_RBUTTONUP = 0x0205
_WM_APP = 0x8000
_WM_TRAY = _WM_APP + 1
_WM_WAKE = _WM_APP + 2
_NIN_BALLOONUSERCLICK = 0x0405

_NIM_ADD = 0
_NIM_MODIFY = 1
_NIM_DELETE = 2
_NIF_MESSAGE = 0x01
_NIF_ICON = 0x02
_NIF_TIP = 0x04
_NIF_INFO = 0x10
_NIIF_USER = 0x04

_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010
_IDI_APPLICATION = 32512
_SM_CXSMICON = 49
_SM_CYSMICON = 50
_MF_STRING = 0x0000
_TPM_RIGHTBUTTON = 0x0002

_ERROR_CLASS_ALREADY_EXISTS = 1410

_LRESULT = ctypes.c_ssize_t


def _units(char: str) -> int:
    """Windows가 세는 글자 수(UTF-16 단위). 그림 문자 같은 것은 한 글자가 둘이다."""
    return 2 if ord(char) > 0xFFFF else 1


def clip(text: str, limit: int) -> str:
    """알림 칸에 들어가게 줄인다. 줄바꿈 같은 제어 문자는 빈칸으로 바꾼다.

    `limit`은 Windows가 세는 길이다. 넘으면 칸에 넣을 때 오류가 나서 알림이 뜨지 않는다.
    """
    cleaned = "".join(char if char.isprintable() else " " for char in text).strip()
    if sum(_units(char) for char in cleaned) <= limit:
        return cleaned
    kept = []
    room = limit - 1  # 말줄임표의 자리
    for char in cleaned:
        room -= _units(char)
        if room < 0:
            break
        kept.append(char)
    return "".join(kept).rstrip() + "…"


class TrayIcon:
    """알림 영역의 아이콘 하나. Windows에서만 만든다."""

    def __init__(
        self,
        *,
        on_open: Callable[[], None],
        on_quit: Callable[[], None],
        icon_path: Path = ICON_PATH,
        tip: str = APP_NAME,
    ) -> None:
        self._on_open = on_open
        self._on_quit = on_quit
        self._icon_path = icon_path
        self._tip = tip
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._shown = False
        self._hwnd: int | None = None
        # (제목, 본문, 눌렀을 때 할 일). 다른 스레드가 넣고 아이콘 스레드가 꺼낸다.
        self._pending: queue.SimpleQueue[tuple[str, str, Callable[[], None] | None]] = (
            queue.SimpleQueue()
        )
        self._on_notice_click: Callable[[], None] | None = None
        # 창을 만드는 도중에도 메시지가 오므로 미리 비워 둔다.
        self._taskbar_created = 0
        self._icon = 0
        self._instance = None
        self._retries_left = _RETRY_LIMIT
        # 끄라고 알렸는지와, 우리가 스스로 내리는 중인지.
        self._quit_sent = False
        self._stopping = False

    @property
    def shown(self) -> bool:
        """아이콘이 알림 영역에 올라갔는지."""
        return self._shown

    def start(self) -> bool:
        """아이콘을 올린다. 올리지 못하면 False를 돌려주고 프로그램은 그대로 돈다.

        알림 영역이 없는 세션(원격 실행, 검사용 서버)에서는 올릴 수 없다.
        """
        if self._thread is not None:
            return self._shown
        self._thread = threading.Thread(target=self._run, name="figurevault-tray", daemon=True)
        self._thread.start()
        self._ready.wait(_START_TIMEOUT_SECONDS)
        return self._shown

    def notify(self, title: str, body: str, on_click: Callable[[], None] | None = None) -> None:
        """알림을 띄운다. 어느 스레드에서 불러도 된다. 아이콘이 없으면 아무 일도 하지 않는다."""
        hwnd = self._hwnd
        if not self._shown or hwnd is None:
            return
        self._pending.put((clip(title, TITLE_MAX_LENGTH), clip(body, BODY_MAX_LENGTH), on_click))
        self._api.user32.PostMessageW(hwnd, _WM_WAKE, 0, 0)

    def stop(self) -> None:
        """아이콘을 내리고 스레드를 끝낸다. 어느 스레드에서 불러도 된다."""
        thread = self._thread
        hwnd = self._hwnd
        if thread is None:
            return
        # 프로그램이 스스로 내리는 것이므로 끄라고 다시 알리지 않는다.
        self._stopping = True
        if hwnd is not None and thread.is_alive():
            self._api.user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        if thread is not threading.current_thread():
            thread.join(_STOP_TIMEOUT_SECONDS)

    # --- 아이콘 스레드에서 도는 것 ---

    def _run(self) -> None:
        try:
            self._api = _Win32()
            self._create()
        except Exception:
            logger.exception("알림 영역 아이콘을 만들지 못했습니다")
            self._ready.set()
            return
        self._ready.set()
        if not self._shown:
            logger.info("알림 영역 아이콘을 올리지 못했습니다. 프로그램은 그대로 돕니다.")
        user32 = self._api.user32
        message = wintypes.MSG()
        # 0은 끝내라는 뜻, -1은 오류다.
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        self._hwnd = None
        self._shown = False
        user32.UnregisterClassW(WINDOW_CLASS, self._instance)

    def _create(self) -> None:
        api = self._api
        user32 = api.user32
        instance = api.kernel32.GetModuleHandleW(None)

        # 콜백은 창이 살아 있는 동안 지워지면 안 된다.
        self._window_proc = api.WNDPROC(self._handle)
        window_class = api.WNDCLASSW()
        window_class.lpfnWndProc = self._window_proc
        window_class.hInstance = instance
        window_class.lpszClassName = WINDOW_CLASS
        self._instance = instance
        if not user32.RegisterClassW(ctypes.byref(window_class)):
            error = ctypes.get_last_error()
            if error != _ERROR_CLASS_ALREADY_EXISTS:
                raise ctypes.WinError(error)

        # 보이지 않는 창. 아이콘이 보내는 메시지를 받는 데만 쓴다.
        hwnd = user32.CreateWindowExW(
            0, WINDOW_CLASS, APP_NAME, 0, 0, 0, 0, 0, None, None, instance, None
        )
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self._hwnd = hwnd

        # 작업 표시줄이 다시 떴을 때(탐색기 재시작) 아이콘을 다시 올리라고 오는 메시지.
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._icon = self._load_icon()
        self._shown = self._add_icon()
        if not self._shown:
            user32.SetTimer(hwnd, _RETRY_TIMER_ID, _RETRY_INTERVAL_MS, None)

    def _load_icon(self) -> int:
        user32 = self._api.user32
        icon = user32.LoadImageW(
            None,
            str(self._icon_path),
            _IMAGE_ICON,
            user32.GetSystemMetrics(_SM_CXSMICON),
            user32.GetSystemMetrics(_SM_CYSMICON),
            _LR_LOADFROMFILE,
        )
        if icon:
            return icon
        # 아이콘 파일을 읽지 못해도 기본 아이콘으로 올린다.
        return user32.LoadIconW(None, _IDI_APPLICATION)

    def _icon_data(self, flags: int):
        data = self._api.NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(data)
        data.hWnd = self._hwnd
        data.uID = 1
        data.uFlags = flags
        data.uCallbackMessage = _WM_TRAY
        data.hIcon = self._icon
        data.szTip = clip(self._tip, _TIP_MAX_LENGTH)
        return data

    def _add_icon(self) -> bool:
        """아이콘을 올린다. 이미 올라가 있으면 고쳐 올린다.

        작업 표시줄이 다시 떴다는 메시지는 화면 배율이 바뀔 때도 온다. 그때는 아이콘이 이미
        있어 올리기가 실패하므로, 고치기가 되면 올라가 있는 것으로 본다.
        """
        data = self._icon_data(_NIF_MESSAGE | _NIF_ICON | _NIF_TIP)
        shell32 = self._api.shell32
        if shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(data)):
            return True
        return bool(shell32.Shell_NotifyIconW(_NIM_MODIFY, ctypes.byref(data)))

    def _quit(self) -> None:
        """프로그램을 끄라고 한 번만 알린다."""
        if self._quit_sent:
            return
        self._quit_sent = True
        self._on_quit()

    def _handle(self, hwnd, message, wparam, lparam):
        """창이 받은 메시지. 여기서 난 오류가 Windows 쪽으로 넘어가지 않게 붙잡는다."""
        try:
            handled = self._dispatch(hwnd, message, wparam, lparam)
        except Exception:
            logger.exception("알림 영역 아이콘 처리 중 오류")
            handled = False
        if handled:
            return 0
        return self._api.user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _dispatch(self, hwnd, message, wparam, lparam) -> bool:
        user32 = self._api.user32
        if message == _WM_TRAY:
            event = lparam & 0xFFFF
            if event == _WM_LBUTTONUP:
                self._on_open()
            elif event in (_WM_RBUTTONUP, _WM_CONTEXTMENU):
                self._show_menu(hwnd)
            elif event == _NIN_BALLOONUSERCLICK and self._on_notice_click is not None:
                self._on_notice_click()
            return True
        if message == _WM_COMMAND:
            command = wparam & 0xFFFF
            if command == ID_OPEN:
                self._on_open()
            elif command == ID_QUIT:
                self._quit()
                user32.DestroyWindow(hwnd)
            return True
        if message == _WM_TIMER and wparam == _RETRY_TIMER_ID:
            self._retries_left -= 1
            if not self._shown:
                self._shown = self._add_icon()
            if self._shown or self._retries_left <= 0:
                user32.KillTimer(hwnd, _RETRY_TIMER_ID)
            return True
        if message == _WM_ENDSESSION:
            # 로그오프하거나 PC를 끌 때. 서버가 하던 일을 마치고 내려가게 알린다.
            if wparam:
                self._quit()
            return True
        if message == _WM_WAKE:
            self._show_pending()
            return True
        if message == _WM_DESTROY:
            data = self._icon_data(0)
            self._api.shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(data))
            # 메뉴의 `종료`가 아닌 길로 창이 닫혔을 때도(다른 프로그램이 닫으라고 보낸 경우)
            # 프로그램을 끈다. 아이콘만 사라지고 서버가 남으면 끌 수단이 없다.
            if not self._stopping:
                self._quit()
            user32.PostQuitMessage(0)
            return True
        if self._taskbar_created and message == self._taskbar_created:
            self._shown = self._add_icon()
            return True
        return False

    def _show_menu(self, hwnd) -> None:
        user32 = self._api.user32
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        try:
            user32.AppendMenuW(menu, _MF_STRING, ID_OPEN, MENU_OPEN)
            user32.AppendMenuW(menu, _MF_STRING, ID_QUIT, MENU_QUIT)
            user32.SetMenuDefaultItem(menu, ID_OPEN, 0)
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            # 창을 앞으로 가져와야 메뉴 밖을 눌렀을 때 메뉴가 닫힌다.
            user32.SetForegroundWindow(hwnd)
            user32.TrackPopupMenu(menu, _TPM_RIGHTBUTTON, point.x, point.y, 0, hwnd, None)
            user32.PostMessageW(hwnd, _WM_NULL, 0, 0)
        finally:
            user32.DestroyMenu(menu)

    def _show_pending(self) -> None:
        """밀린 알림 가운데 마지막 것만 띄운다. 알림은 한 번에 하나만 보인다."""
        latest = None
        while True:
            try:
                latest = self._pending.get_nowait()
            except queue.Empty:
                break
        if latest is None or not self._shown:
            return
        title, body, on_click = latest
        data = self._icon_data(_NIF_INFO)
        data.szInfoTitle = title
        data.szInfo = body
        data.dwInfoFlags = _NIIF_USER
        if self._api.shell32.Shell_NotifyIconW(_NIM_MODIFY, ctypes.byref(data)):
            self._on_notice_click = on_click


class _Win32:
    """이 모듈이 부르는 Windows 함수와 구조체.

    인자의 형식을 적어 두어 64비트에서 값이 잘리지 않게 한다.
    """

    def __init__(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        self.WNDPROC = ctypes.WINFUNCTYPE(
            _LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", self.WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", GUID),
                ("hBalloonIcon", wintypes.HICON),
            ]

        self.WNDCLASSW = WNDCLASSW
        self.NOTIFYICONDATAW = NOTIFYICONDATAW

        def declare(function, restype, *argtypes) -> None:
            function.restype = restype
            function.argtypes = list(argtypes)

        hwnd, uint, wparam, lparam = wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        declare(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
        declare(user32.RegisterClassW, wintypes.ATOM, ctypes.POINTER(WNDCLASSW))
        declare(
            user32.CreateWindowExW,
            hwnd,
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            hwnd,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        )
        declare(user32.UnregisterClassW, wintypes.BOOL, wintypes.LPCWSTR, wintypes.HINSTANCE)
        declare(user32.DefWindowProcW, _LRESULT, hwnd, uint, wparam, lparam)
        declare(user32.DestroyWindow, wintypes.BOOL, hwnd)
        declare(user32.PostQuitMessage, None, ctypes.c_int)
        declare(user32.PostMessageW, wintypes.BOOL, hwnd, uint, wparam, lparam)
        declare(user32.GetMessageW, ctypes.c_int, ctypes.POINTER(wintypes.MSG), hwnd, uint, uint)
        declare(user32.TranslateMessage, wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
        declare(user32.DispatchMessageW, _LRESULT, ctypes.POINTER(wintypes.MSG))
        declare(user32.RegisterWindowMessageW, uint, wintypes.LPCWSTR)
        declare(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
        declare(user32.SetTimer, ctypes.c_size_t, hwnd, ctypes.c_size_t, uint, ctypes.c_void_p)
        declare(user32.KillTimer, wintypes.BOOL, hwnd, ctypes.c_size_t)
        declare(
            user32.LoadImageW,
            wintypes.HANDLE,
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            uint,
            ctypes.c_int,
            ctypes.c_int,
            uint,
        )
        # 둘째 인자는 이름이 아니라 번호(기본 아이콘)를 넘기므로 포인터 크기의 정수로 받는다.
        declare(user32.LoadIconW, wintypes.HICON, wintypes.HINSTANCE, ctypes.c_void_p)
        declare(user32.CreatePopupMenu, wintypes.HMENU)
        declare(
            user32.AppendMenuW,
            wintypes.BOOL,
            wintypes.HMENU,
            uint,
            ctypes.c_size_t,
            wintypes.LPCWSTR,
        )
        declare(user32.SetMenuDefaultItem, wintypes.BOOL, wintypes.HMENU, uint, uint)
        declare(user32.DestroyMenu, wintypes.BOOL, wintypes.HMENU)
        declare(user32.GetCursorPos, wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
        declare(user32.SetForegroundWindow, wintypes.BOOL, hwnd)
        declare(
            user32.TrackPopupMenu,
            wintypes.BOOL,
            wintypes.HMENU,
            uint,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            hwnd,
            ctypes.c_void_p,
        )
        declare(
            shell32.Shell_NotifyIconW,
            wintypes.BOOL,
            wintypes.DWORD,
            ctypes.POINTER(NOTIFYICONDATAW),
        )

        self.user32 = user32
        self.shell32 = shell32
        self.kernel32 = kernel32


def create_tray(*, on_open: Callable[[], None], on_quit: Callable[[], None]) -> TrayIcon | None:
    """Windows에서만 아이콘을 만든다. 그 밖에는 None."""
    if sys.platform != "win32":
        return None
    return TrayIcon(on_open=on_open, on_quit=on_quit)
