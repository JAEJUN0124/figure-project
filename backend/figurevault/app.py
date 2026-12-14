"""서버 조립: 모델, 컨트롤러, 화면 파일, 보호 미들웨어를 한 프로세스에 묶는다."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import mimetypes
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from starlette.responses import FileResponse, PlainTextResponse
from starlette.staticfiles import StaticFiles

from figurevault import APP_NAME, __version__
from figurevault.config import Settings, load_settings
from figurevault.controllers import backup, items, search, stats, system
from figurevault.controllers import settings as settings_api
from figurevault.controllers.errors import register_error_handlers
from figurevault.db import create_db_engine, make_session_factory, run_migrations
from figurevault.desktop.autostart import Autostart
from figurevault.jobs.daily_collection import run_daily_collection
from figurevault.models.backup import Backup
from figurevault.models.catalog import Catalog, ProductFetcher
from figurevault.models.collection import PriceCollection, PriceEvent
from figurevault.models.preferences import Preferences
from figurevault.security import LocalOnlyMiddleware
from figurevault.services.fetcher import Fetcher
from figurevault.views.notice_view import render_notice

logger = logging.getLogger("figurevault")

# 알림을 띄우는 것: (제목, 본문). 트레이 아이콘이 있을 때만 있다.
Notifier = Callable[[str, str], None]

# Windows는 파일 형식을 레지스트리에서 읽어, PC에 따라 .js가 text/plain으로 나올 수 있다.
# 그러면 브라우저가 스크립트를 막아 화면이 비므로 화면 파일의 형식을 고정한다.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")

# 목록(`/`) 말고 화면이 쓰는 주소. 화면 파일(index.html)을 그대로 준다.
# 상세 화면의 주소는 숫자로 된 상품 id만 받는다.
SCREEN_PATHS = ("/stats", "/items/{item_id:int}")


def create_app(
    settings: Settings | None = None,
    *,
    fetcher: ProductFetcher | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    auto_collect: bool = False,
    autostart: Autostart | None = None,
    notifier: Notifier | None = None,
) -> FastAPI:
    """`fetcher`와 `transport`는 테스트에서 샵 요청을 대신할 때만 넘긴다.

    `auto_collect`를 켜면 서버가 떠 있는 동안 하루 1회 수집이 돈다. 실행 진입점만 켠다.
    `autostart`와 `notifier`는 Windows용 실행 파일로 떴을 때만 있다 (기획서 F-07). 없으면
    그 설정은 쓸 수 없는 것으로 답한다. `notifier`는 서버를 만든 뒤에 `app.state.notifier`로
    끼워도 된다.
    """
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    engine = create_db_engine(settings.db_url)
    run_migrations(engine)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        job = None
        if auto_collect:
            job = asyncio.create_task(run_daily_collection(app.state.collection, announce=announce))
        try:
            yield
        finally:
            if job is not None:
                job.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await job
            engine.dispose()

    # API 문서 화면은 외부 스크립트를 불러오므로 두지 않는다.
    app = FastAPI(
        title=APP_NAME,
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.fetcher = fetcher or Fetcher(session_factory, transport=transport)
    app.state.catalog = Catalog(session_factory, app.state.fetcher)
    app.state.collection = PriceCollection(session_factory, app.state.fetcher)
    app.state.auto_collect = auto_collect
    app.state.backup = Backup(session_factory)
    app.state.preferences = Preferences(session_factory)
    app.state.autostart = autostart
    app.state.notifier = notifier

    def announce(events: tuple[PriceEvent, ...]) -> None:
        """수집에서 가격이 내렸거나 품절이 풀린 살 것을 알림 한 번으로 띄운다."""
        notify = app.state.notifier
        if notify is None or not app.state.preferences.notify_enabled():
            return
        notice = render_notice(events)
        if notice is not None:
            notify(*notice)

    app.state.announce = announce

    app.include_router(backup.router, prefix="/api")
    app.include_router(settings_api.router, prefix="/api")
    app.include_router(items.router, prefix="/api")
    app.include_router(search.router, prefix="/api")
    app.include_router(stats.router, prefix="/api")
    app.include_router(system.router, prefix="/api")
    register_error_handlers(app)

    index_file = settings.static_dir / "index.html"
    if index_file.is_file():
        # 화면이 주소로 나뉜다(목록 `/`, 통계 `/stats`, 상세 `/items/<id>`). 그 주소로 바로
        # 열거나 새로 고쳐도 같은 화면 파일을 준다.
        async def _screen() -> FileResponse:
            return FileResponse(index_file)

        for page_path in SCREEN_PATHS:
            app.add_api_route(page_path, _screen, methods=["GET"], include_in_schema=False)

        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="static")
    else:

        @app.get("/", include_in_schema=False)
        async def _missing_frontend() -> PlainTextResponse:
            return PlainTextResponse(
                "화면 파일이 없습니다. frontend 폴더에서 npm run build를 실행해 주세요.",
                status_code=503,
            )

    app.add_middleware(
        LocalOnlyMiddleware,
        allowed_hosts=settings.allowed_hosts,
        allowed_origins=settings.allowed_origins,
    )
    return app
