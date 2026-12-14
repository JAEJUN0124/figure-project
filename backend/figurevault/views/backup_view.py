"""백업과 설정의 응답 모양 (docs/api.md 5, 6장)."""

from __future__ import annotations

from pydantic import BaseModel

from figurevault.models.backup import BackupSummary
from figurevault.views.item_view import format_time


class BackupSummaryView(BaseModel):
    exported_at: str
    items: int
    prices: int
    purchases: int


class SettingsView(BaseModel):
    # null은 지금 실행 방식에서는 쓸 수 없는 설정이라는 뜻이다.
    autostart: bool | None
    notify: bool | None


def render_backup_summary(summary: BackupSummary) -> BackupSummaryView:
    return BackupSummaryView(
        exported_at=format_time(summary.exported_at) or "",
        items=summary.items,
        prices=summary.prices,
        purchases=summary.purchases,
    )
