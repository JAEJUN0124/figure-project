"""실행 창이 없을 때 시작하지 못한 이유를 알리는 창 (기획서 F-07)."""

from __future__ import annotations

import sys

from figurevault import APP_NAME

_MB_OK = 0x0
_MB_ICONERROR = 0x10
_MB_SETFOREGROUND = 0x10000


def show_error(text: str) -> None:
    """Windows의 메시지 창으로 알린다. 다른 OS에서는 아무 일도 하지 않는다."""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MessageBoxW(None, text, APP_NAME, _MB_OK | _MB_ICONERROR | _MB_SETFOREGROUND)
    except OSError:
        # 알릴 수단이 없다. 부르는 쪽이 기록 파일에 따로 남긴다.
        pass
