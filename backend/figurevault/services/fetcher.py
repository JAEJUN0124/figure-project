"""수집기: 샵으로 나가는 유일한 통로 (기획서 5.2, 9.1).

모든 요청은 대기열 하나를 거친다. 요청 간격, 하루 상한, 거절 응답 뒤의 중지를
여기서 강제하므로 부르는 쪽이 따로 지킬 것은 없다.

간격은 두 가지다. 자동 수집은 10초, 사용자가 직접 누른 요청(검색, 등록)은 1초이고,
어느 쪽이든 바로 앞 요청이 끝난 때부터 잰다. 하루 상한과 거절 응답 뒤의 중지는
두 가지에 똑같이 적용된다.

거절 응답을 받으면 그날은 더 요청하지 않는다. 샵의 응답을 받은 날을 기준으로 3일 연속
거절되면 중지 상태가 되고, 사용자가 풀 때까지 어떤 요청도 보내지 않는다.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, tzinfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from figurevault import APP_NAME, __version__
from figurevault.config import (
    CONNECT_TIMEOUT_SECONDS,
    DAILY_REQUEST_LIMIT,
    MAX_RESPONSE_BYTES,
    MIN_REQUEST_INTERVAL_SECONDS,
    REFUSAL_DAYS_BEFORE_HALT,
    REFUSAL_STATUS_CODES,
    REQUEST_TIMEOUT_SECONDS,
    USER_REQUEST_INTERVAL_SECONDS,
)
from figurevault.db import utcnow
from figurevault.errors import (
    CollectionHalted,
    DailyLimitReached,
    FetchFailed,
    ProductNotFound,
    ShopRefused,
    ShopUnreachable,
)
from figurevault.localtime import local_date, local_day_end, local_day_start
from figurevault.models.app_state import AppState
from figurevault.models.fetch_log import FetchLog
from figurevault.services.page_parser import ProductInfo, parse_product_page
from figurevault.services.search_parser import SearchPage, parse_search_page
from figurevault.services.shop_url import build_product_url, build_search_url

# 도구 이름과 버전만 넣는다. 브라우저로 위장하지 않고 개인 정보를 넣지 않는다.
USER_AGENT = f"{APP_NAME}/{__version__}"
# 네트워크 오류에 한해 한 번 다시 시도한다.
MAX_ATTEMPTS = 2
# 사용자가 중지를 푼 시각을 적어 두는 이름. 이 시각보다 앞선 거절은 연속으로 세지 않는다.
RESUMED_AT_KEY = "collection_resumed_at"


class _ResponseTooLarge(Exception):
    pass


class _UnexpectedEncoding(Exception):
    pass


class _DayChanged(Exception):
    """다시 시도하려는데 날짜가 바뀜. 다시 시도하지 않는다."""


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
        # 인증서 묶음을 읽는 데 0.3초쯤 걸려서 요청마다 다시 만들지 않고 한 번 만들어 둔다.
        # 가짜 전송 계층을 쓰는 테스트에서는 쓰이지 않으므로 만들지 않는다.
        self._ssl_context = httpx.create_ssl_context(trust_env=False) if transport is None else None
        # 바로 앞 요청이 끝난 시각. 실행 중에는 PC 시계가 바뀌어도 영향받지 않는
        # 단조 시계로 잰다. 프로그램을 다시 켠 직후에만 기록의 마지막 요청 시각을 쓴다.
        self._last_request_end = self._last_end_from_log()

    async def fetch_product(
        self,
        product_no: int,
        *,
        by_user: bool = False,
        before_send: Callable[[], None] | None = None,
    ) -> ProductInfo:
        """상품 페이지를 한 번 요청해 상품 정보를 읽는다.

        `by_user`는 사용자가 직접 누른 등록일 때만 켠다. 자동 수집은 끈 채로 부른다.
        `before_send`는 간격을 다 기다리고 요청을 보내기 바로 전에 부른다. 여기서 오류를 내면
        요청을 보내지 않고 그 오류를 그대로 올린다. 수집이 "오늘 이 상품을 시도했다"를
        요청과 같은 순간에 남기는 데 쓴다.
        """
        url = build_product_url(product_no)
        interval = USER_REQUEST_INTERVAL_SECONDS if by_user else MIN_REQUEST_INTERVAL_SECONDS
        html = await self._get(url, interval, before_send)
        return parse_product_page(html, product_no)

    async def search_products(self, keyword: str) -> SearchPage:
        """검색 결과 첫 페이지를 한 번 요청한다. 사용자가 직접 누를 때만 부른다."""
        url = build_search_url(keyword)
        try:
            html = await self._get(url, USER_REQUEST_INTERVAL_SECONDS)
        except ProductNotFound:
            # 검색 페이지가 없다는 응답은 상품이 없다는 뜻이 아니다.
            raise FetchFailed("검색 페이지 없음") from None
        return parse_search_page(html)

    def requests_today(self) -> int:
        with self._session_factory() as session:
            return self._count_today(session)

    def paused_today(self) -> bool:
        with self._session_factory() as session:
            return self._refused_today(session)

    def halted(self) -> bool:
        """샵이 여러 날 연속 거절해 수집이 중지된 상태인지."""
        with self._session_factory() as session:
            return self._halted(session)

    def resume(self) -> None:
        """사용자가 중지를 푼다. 오늘 받은 거절은 그대로라서 다시 시도하는 것은 다음 날부터다.

        중지 상태가 아니면 아무것도 바꾸지 않는다. 그때 시각을 남기면 지금까지 센 연속 거절이
        처음으로 돌아가 버린다.
        """
        with self._session_factory() as session:
            if not self._halted(session):
                return
            entry = session.get(AppState, RESUMED_AT_KEY)
            value = self._now().astimezone(UTC).isoformat()
            if entry is None:
                session.add(AppState(key=RESUMED_AT_KEY, value=value))
            else:
                entry.value = value
            session.commit()

    # --- 요청 보내기 ---

    async def _get(
        self, url: str, interval: float, before_send: Callable[[], None] | None = None
    ) -> str:
        sent_on: list[date] = []

        def first_send() -> None:
            if before_send is not None:
                before_send()
            sent_on.append(local_date(self._now(), self._local_tz))

        def retry_send() -> None:
            # 다시 시도는 처음 보낸 요청의 연장이라 `before_send`를 다시 부르지 않는다.
            # 다만 간격을 기다리는 사이에 날짜가 바뀌었으면 보내지 않는다. 어제의 요청이
            # 오늘의 요청으로 넘어가 하루 계산이 어긋나지 않게 한다.
            if local_date(self._now(), self._local_tz) != sent_on[0]:
                raise _DayChanged()

        # 한 번이라도 샵에 닿았는지. 연결조차 못 한 시도만 있었을 때와 구분한다.
        reached_shop = False
        failure: Exception | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                status, body, failure = await self._send(
                    url, interval, first_send if attempt == 1 else retry_send
                )
            except _DayChanged:
                break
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
            if not isinstance(failure, httpx.ConnectError | httpx.ConnectTimeout):
                reached_shop = True
            if not isinstance(failure, httpx.TransportError | TimeoutError):
                break
        if not reached_shop:
            # 모든 시도가 연결조차 하지 못했다. 요청이 샵에 닿지 않았으므로 부르는 쪽이
            # 구분할 수 있게 한다.
            raise ShopUnreachable(f"연결 실패: {type(failure).__name__}") from None
        raise FetchFailed(f"요청 실패: {type(failure).__name__}") from None

    async def _send(
        self, url: str, interval: float, before_send: Callable[[], None]
    ) -> tuple[int | None, str, Exception | None]:
        """차례가 오면 요청을 한 번 보낸다. (응답 코드, 본문, 실패)를 돌려준다.

        요청은 한 번에 한 건만 나간다. 간격이 남았으면 차례를 내려놓고 기다린 뒤 다시 잰다.
        자동 수집이 10초를 기다리는 사이에 사용자가 누른 요청(1초)이 먼저 나갈 수 있고,
        그러면 자동 수집은 그 요청이 끝난 때부터 간격을 다시 기다린다.
        """
        while True:
            async with self._lock:
                self._ensure_allowed()
                wait = self._interval_left(interval)
                if wait <= 0:
                    before_send()
                    return await self._send_now(url)
            await self._sleep(wait)

    async def _send_now(self, url: str) -> tuple[int | None, str, Exception | None]:
        # 요청 도중에 끝나도 상한 계산에 들어가도록 보내기 전에 기록한다.
        log_id = self._log_request(self._now())
        received: list[int] = []

        def on_status(status: int) -> None:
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
            self._last_request_end = self._monotonic()
        return (received[0] if received else None), body, failure

    def _ensure_allowed(self) -> None:
        with self._session_factory() as session:
            if self._halted(session):
                raise CollectionHalted("연속 거절로 수집을 중지한 상태")
            if self._refused_today(session):
                raise ShopRefused("오늘 거절 응답을 받아 수집을 멈춤")
            if self._count_today(session) >= DAILY_REQUEST_LIMIT:
                raise DailyLimitReached()

    def _interval_left(self, interval: float) -> float:
        """바로 앞 요청이 끝난 때부터 간격을 채우려면 더 기다려야 하는 시간(초)."""
        if self._last_request_end is None:
            return 0.0
        return min(self._last_request_end + interval - self._monotonic(), interval)

    async def _request(self, url: str, on_status: Callable[[int], None]) -> str:
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            # 요청마다 새 클라이언트를 써서 쿠키가 이어지지 않게 한다.
            # trust_env=False: 환경 변수에 설정된 프록시를 쓰지 않는다.
            # verify: 인증서 검증은 늘 켜 둔다. 미리 만든 검증 설정을 다시 쓸 뿐이다.
            async with httpx.AsyncClient(
                transport=self._transport,
                verify=self._ssl_context if self._ssl_context is not None else True,
                follow_redirects=False,
                trust_env=False,
                timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS),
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

    def _today(self):
        """오늘(PC의 현지 날짜)에 보낸 요청을 고르는 조건.

        끝도 함께 묶는다. PC 시계가 앞서 있을 때 남은 기록이 시계를 바로잡은 뒤에도
        그 날짜가 될 때까지 '오늘'로 세어지지 않게 한다.
        """
        now = self._now()
        return (
            FetchLog.requested_at >= local_day_start(now, self._local_tz),
            FetchLog.requested_at < local_day_end(now, self._local_tz),
        )

    def _count_today(self, session: Session) -> int:
        query = select(func.count(FetchLog.id)).where(*self._today())
        return session.scalar(query) or 0

    def _refused_today(self, session: Session) -> bool:
        query = (
            select(FetchLog.id)
            .where(*self._today())
            .where(FetchLog.status_code.in_(REFUSAL_STATUS_CODES))
            .limit(1)
        )
        return session.scalar(query) is not None

    def _halted(self, session: Session) -> bool:
        """샵이 응답한 가장 최근의 날들이 연달아 거절을 받았는지.

        따로 세는 값을 두지 않고 요청 기록에서 계산한다. 샵의 응답을 한 번도 받지 못한 날
        (PC가 꺼져 있던 날, 네트워크가 끊겨 있던 날)은 건너뛴다. 사용자가 중지를 풀었으면
        그 뒤의 기록만 본다.
        """
        # 하루에 상한까지만 보내므로 이만큼이면 최근의 날들을 다 담는다.
        query = (
            select(FetchLog.requested_at, FetchLog.status_code)
            .where(FetchLog.status_code.is_not(None))
            .order_by(FetchLog.id.desc())
            .limit(REFUSAL_DAYS_BEFORE_HALT * DAILY_REQUEST_LIMIT)
        )
        resumed_at = self._resumed_at(session)
        if resumed_at is not None:
            query = query.where(FetchLog.requested_at > resumed_at)

        refused_by_day: dict[date, bool] = {}
        for requested_at, status_code in session.execute(query):
            day = local_date(requested_at, self._local_tz)
            if day not in refused_by_day:
                if len(refused_by_day) == REFUSAL_DAYS_BEFORE_HALT:
                    break
                refused_by_day[day] = False
            if status_code in REFUSAL_STATUS_CODES:
                refused_by_day[day] = True
        return len(refused_by_day) == REFUSAL_DAYS_BEFORE_HALT and all(refused_by_day.values())

    def _resumed_at(self, session: Session) -> datetime | None:
        entry = session.get(AppState, RESUMED_AT_KEY)
        if entry is None:
            return None
        try:
            value = datetime.fromisoformat(entry.value)
        except ValueError:
            return None
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)

    def _last_end_from_log(self) -> float | None:
        """기록의 마지막 요청 시각을 단조 시계의 값으로 옮긴다. 다시 켠 직후에 쓴다.

        가장 긴 간격보다 오래됐으면 기다릴 일이 없으므로 None이다.
        """
        with self._session_factory() as session:
            last = session.scalar(select(func.max(FetchLog.requested_at)))
        if last is None:
            return None
        # 집계 함수의 결과는 열 형식 변환을 거치지 않을 수 있어 시간대를 직접 붙인다.
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        # PC 시계가 뒤로 가 있으면(지난 시간이 음수) 방금 요청한 것으로 보고 한 간격을 다 기다린다.
        elapsed = max((self._now() - last).total_seconds(), 0.0)
        if elapsed >= MIN_REQUEST_INTERVAL_SECONDS:
            return None
        return self._monotonic() - elapsed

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
