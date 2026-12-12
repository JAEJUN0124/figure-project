"""통계 API (docs/api.md 3.1)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from figurevault.views.stats_view import StatsView, render_stats

router = APIRouter()


@router.get("/stats")
async def stats(request: Request) -> StatsView:
    """등록한 상품을 합친 값과 수집 현황. 저장된 값만 읽고 샵에는 묻지 않는다."""
    fetcher = request.app.state.fetcher
    return render_stats(
        request.app.state.catalog.overview(),
        requests_today=fetcher.requests_today(),
        paused_today=fetcher.paused_today(),
        halted=fetcher.halted(),
    )
