"""수집 현황과 상태 확인의 응답 모양 (docs/api.md 3, 4장)."""

from __future__ import annotations

from pydantic import BaseModel


class CollectorView(BaseModel):
    requests_today: int
    daily_limit: int
    paused_today: bool
    halted: bool


class HealthView(BaseModel):
    app: str
    version: str
