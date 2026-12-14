"""사용자가 고른 설정 (기획서 F-07). 도구 상태 값(app_state)에 둔다."""

from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from figurevault.models.app_state import AppState

NOTIFY_KEY = "notify_changes"
_ON = "1"
_OFF = "0"


class Preferences:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def notify_enabled(self) -> bool:
        """가격 내림과 재입고를 알릴지. 고른 적이 없으면 알린다."""
        with self._session_factory() as session:
            entry = session.get(AppState, NOTIFY_KEY)
            return entry is None or entry.value != _OFF

    def set_notify(self, enabled: bool) -> None:
        value = _ON if enabled else _OFF
        with self._session_factory() as session:
            entry = session.get(AppState, NOTIFY_KEY)
            if entry is None:
                session.add(AppState(key=NOTIFY_KEY, value=value))
            else:
                entry.value = value
            session.commit()
