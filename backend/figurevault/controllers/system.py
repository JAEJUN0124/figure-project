"""수집 현황과 상태 확인 API (docs/api.md 3, 4장)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from figurevault import APP_NAME, __version__
from figurevault.config import DAILY_REQUEST_LIMIT
from figurevault.views.system_view import CollectorView, HealthView

router = APIRouter()


@router.get("/health")
async def health() -> HealthView:
    return HealthView(app=APP_NAME, version=__version__)


@router.get("/collector")
async def collector(request: Request) -> CollectorView:
    fetcher = request.app.state.fetcher
    return CollectorView(
        requests_today=fetcher.requests_today(),
        daily_limit=DAILY_REQUEST_LIMIT,
        paused_today=fetcher.paused_today(),
    )
