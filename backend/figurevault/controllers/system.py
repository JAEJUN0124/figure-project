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


def _collector_view(fetcher) -> CollectorView:
    return CollectorView(
        requests_today=fetcher.requests_today(),
        daily_limit=DAILY_REQUEST_LIMIT,
        paused_today=fetcher.paused_today(),
        halted=fetcher.halted(),
    )


@router.get("/collector")
async def collector(request: Request) -> CollectorView:
    return _collector_view(request.app.state.fetcher)


@router.post("/collector/resume")
async def resume_collector(request: Request) -> CollectorView:
    """연속 거절로 중지된 수집을 사용자가 다시 켠다. 샵에는 요청을 보내지 않는다."""
    fetcher = request.app.state.fetcher
    fetcher.resume()
    return _collector_view(fetcher)
