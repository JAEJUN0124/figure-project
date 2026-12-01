"""수집기: 샵으로 나가는 유일한 통로 (README 5.2, 9.1).

모든 요청은 대기열 하나를 거친다. 요청 간격, 하루 상한, 거절 응답 뒤의 중지를
여기서 강제하므로 부르는 쪽이 따로 지킬 것은 없다.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, tzinfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from figurevault import APP_NAME, __version__
from figurevault.config import (
    DAILY_REQUEST_LIMIT,
    MAX_RESPONSE_BYTES,
    MIN_REQUEST_INTERVAL_SECONDS,
    REFUSAL_STATUS_CODES,
    REQUEST_TIMEOUT_SECONDS,
)
from figurevault.db import utcnow
from figurevault.errors import (
    DailyLimitReached,
    FetchFailed,
    ProductNotFound,
    ShopRefused,
)
from figurevault.models.fetch_log import FetchLog
from figurevault.services.page_parser import ProductInfo, parse_product_page
from figurevault.services.shop_url import build_product_url

# 도구 이름과 버전만 넣는다. 브라우저로 위장하지 않고 개인 정보를 넣지 않는다.
USER_AGENT = f"{APP_NAME}/{__version__}"
# 네트워크 오류에 한해 한 번 다시 시도한다.
MAX_ATTEMPTS = 2


class _ResponseTooLarge(Exception):
    pass


class _UnexpectedEncoding(Exception):
    pass


class Fetcher:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        now: Callable[[], datetime] = utcnow,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        local_tz: tzinfo | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._transport = transport
        self._now = now
        self._monotonic = monotonic
        self._sleep = sleep
        self._local_tz = local_tz
        self._lock = asyncio.Lock()
        # 다음 요청을 보낼 수 있는 시각. 실행 중에는 PC 시계가 바뀌어도 영향받지 않는
        # 단조 시계로 잰다. 프로그램을 다시 켠 직후에만 기록의 마지막 요청 시각을 쓴다.
        self._next_allowed_at = self._monotonic() + self._wait_left_from_log()

    async def fetch_product(self, product_no: int) -> ProductInfo:
        """상품 페이지를 한 번 요청해 상품 정보를 읽는다."""
        url = build_product_url(product_no)
        async with self._lock:
            html = await self._get(url)
        return parse_product_page(html, product_no)

    def requests_today(self) -> int:
        with self._session_factory() as session:
            return self._count_today(session)

    def paused_today(self) -> bool:
        with self._session_factory() as session:
            return self._refused_today(session)

    # --- 대기열 안에서만 부르는 것 ---

    async def _get(self, url: str) -> str:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._ensure_allowed()
            await self._wait_for_interval()

            # 요청 도중에 끝나도 상한 계산에 들어가도록 보내기 전에 기록한다.
            log_id = self._log_request(self._now())
            received: list[int] = []

            def on_status(status: int, log_id: int = log_id, received: list[int] = received):
                # 본문을 읽거나 연결을 닫다가 실패해도 거절 응답이 남도록 받는 즉시 기록한다.
                received.append(status)
                self._log_status(log_id, status)

            failure: Exception | None = None
            body = ""
            try:
                body = await self._request(url, on_status)
            except (httpx.HTTPError, TimeoutError, _ResponseTooLarge, _UnexpectedEncoding) as exc:
                failure = exc
            finally:
                # 간격은 앞 요청이 끝난 때부터 잰다. 취소되어도 다음 요청은 간격을 지킨다.
                self._next_allowed_at = self._monotonic() + MIN_REQUEST_INTERVAL_SECONDS

            status = received[0] if received else None
            if status in REFUSAL_STATUS_CODES:
                raise ShopRefused(f"거절 응답 {status}")
            if status == 404:
                raise ProductNotFound()
            if status is not None and status != 200:
                # 리다이렉트(3xx)는 따라가지 않고 실패로 둔다.
                raise FetchFailed(f"예상하지 못한 응답 {status}")
            if failure is None:
                return body
            if isinstance(failure, _ResponseTooLarge):
                raise FetchFailed("응답 크기 상한 초과") from None
            if isinstance(failure, _UnexpectedEncoding):
                raise FetchFailed("압축된 응답") from None
            is_network_error = isinstance(failure, httpx.TransportError | TimeoutError)
            if is_network_error and attempt < MAX_ATTEMPTS:
                continue
            raise FetchFailed(f"요청 실패: {type(failure).__name__}") from None
        raise FetchFailed("재시도 소진")  # pragma: no cover

    def _ensure_allowed(self) -> None:
        with self._session_factory() as session:
            if self._refused_today(session):
                raise ShopRefused("오늘 거절 응답을 받아 수집을 멈춤")
            if self._count_today(session) >= DAILY_REQUEST_LIMIT:
                raise DailyLimitReached()

    async def _wait_for_interval(self) -> None:
        wait = self._next_allowed_at - self._monotonic()
        if wait > 0:
            await self._sleep(min(wait, MIN_REQUEST_INTERVAL_SECONDS))

    async def _request(self, url: str, on_status: Callable[[int], None]) -> str:
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            # 요청마다 새 클라이언트를 써서 쿠키가 이어지지 않게 한다.
            # trust_env=False: 환경 변수에 설정된 프록시를 쓰지 않는다.
            async with httpx.AsyncClient(
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
                timeout=REQUEST_TIMEOUT_SECONDS,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html",
                    # 압축을 풀기 전의 크기로 상한을 지키려고 압축 없이 받는다.
                    "Accept-Encoding": "identity",
                },
            ) as client:
                async with client.stream("GET", url) as response:
                    on_status(response.status_code)
                    if response.status_code != 200:
                        return ""
                    encoding = response.headers.get("content-encoding", "identity")
                    if encoding.strip().lower() not in ("", "identity"):
                        raise _UnexpectedEncoding()
                    # 압축된 응답은 위에서 걸렀으므로 받은 그대로의 크기를 센다.
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_RESPONSE_BYTES:
                            raise _ResponseTooLarge()
                        chunks.append(chunk)
                    return b"".join(chunks).decode("utf-8", errors="replace")

    # --- 요청 기록 ---

    def _day_start(self) -> datetime:
        """PC의 현지 날짜 기준으로 오늘이 시작한 시각."""
        local_now = self._now().astimezone(self._local_tz)
        start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start.astimezone(UTC)

    def _count_today(self, session: Session) -> int:
        query = select(func.count(FetchLog.id)).where(FetchLog.requested_at >= self._day_start())
        return session.scalar(query) or 0

    def _refused_today(self, session: Session) -> bool:
        query = (
            select(FetchLog.id)
            .where(FetchLog.requested_at >= self._day_start())
            .where(FetchLog.status_code.in_(REFUSAL_STATUS_CODES))
            .limit(1)
        )
        return session.scalar(query) is not None

    def _wait_left_from_log(self) -> float:
        """기록의 마지막 요청에서 한 간격이 지나기까지 남은 초. 다시 켠 직후에 쓴다."""
        with self._session_factory() as session:
            last = session.scalar(select(func.max(FetchLog.requested_at)))
        if last is None:
            return 0.0
        # 집계 함수의 결과는 열 형식 변환을 거치지 않을 수 있어 시간대를 직접 붙인다.
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        elapsed = (self._now() - last).total_seconds()
        # PC 시계가 뒤로 가 있으면(elapsed < 0) 한 간격을 다 기다린다.
        return min(max(MIN_REQUEST_INTERVAL_SECONDS - elapsed, 0.0), MIN_REQUEST_INTERVAL_SECONDS)

    def _log_request(self, requested_at: datetime) -> int:
        with self._session_factory() as session:
            entry = FetchLog(requested_at=requested_at, status_code=None)
            session.add(entry)
            session.commit()
            return entry.id

    def _log_status(self, log_id: int, status_code: int) -> None:
        with self._session_factory() as session:
            entry = session.get(FetchLog, log_id)
            if entry is not None:
                entry.status_code = status_code
                session.commit()
