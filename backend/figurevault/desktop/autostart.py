"""Windows에 로그인할 때 자동으로 실행 (기획서 F-07, 9.4).

지금 로그인한 사용자의 시작 프로그램 등록에 값 하나만 쓴다. 관리자 권한을 쓰지 않고 다른 값은
건드리지 않는다. 켰는지는 따로 적어 두지 않고 등록된 값을 그대로 읽으므로, 사용자가 Windows의
설정에서 지워도 화면의 스위치와 어긋나지 않는다.
"""

from __future__ import annotations

import sys
from typing import Protocol

from figurevault import APP_NAME

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = APP_NAME
# 자동으로 실행될 때는 브라우저를 열지 않는다.
BACKGROUND_FLAG = "--background"


class Autostart(Protocol):
    def enabled(self) -> bool: ...

    def set(self, enabled: bool) -> None: ...


def launch_command(executable: str) -> str:
    """등록할 명령. 경로에 공백이 있어도 한 덩어리로 읽히게 따옴표로 감싼다."""
    return f'"{executable}" {BACKGROUND_FLAG}'


class RegistryAutostart:
    def __init__(self, command: str, registry) -> None:
        """`registry`는 표준 라이브러리의 winreg이고, 테스트에서는 같은 모양의 가짜를 넘긴다."""
        self._command = command
        self._registry = registry

    def enabled(self) -> bool:
        """지금 이 실행 파일이 등록돼 있는지.

        실행 파일을 다른 폴더로 옮긴 뒤에는 옛 경로가 남아 있어도 꺼진 것으로 본다. 그 값으로는
        실행되지 않기 때문이다. 다시 켜면 지금 경로로 바뀐다.
        """
        registry = self._registry
        try:
            with registry.OpenKey(registry.HKEY_CURRENT_USER, RUN_KEY, 0, registry.KEY_READ) as key:
                value, kind = registry.QueryValueEx(key, VALUE_NAME)
        except OSError:
            return False
        if kind != registry.REG_SZ or not isinstance(value, str):
            return False
        return value.strip().casefold() == self._command.casefold()

    def set(self, enabled: bool) -> None:
        registry = self._registry
        with registry.CreateKeyEx(
            registry.HKEY_CURRENT_USER, RUN_KEY, 0, registry.KEY_SET_VALUE
        ) as key:
            if enabled:
                registry.SetValueEx(key, VALUE_NAME, 0, registry.REG_SZ, self._command)
                return
            try:
                registry.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                # 이미 없으면 꺼진 것이다.
                pass


def create_autostart() -> Autostart | None:
    """Windows용 실행 파일로 떴을 때만 쓸 수 있다. 그 밖에는 None.

    개발 환경에서는 등록할 실행 파일이 없다(파이썬 자체를 등록하게 된다).
    """
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    import winreg

    return RegistryAutostart(launch_command(sys.executable), winreg)
