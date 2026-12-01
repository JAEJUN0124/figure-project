"""로컬 서버 보호 (README 9.2, 9.3).

로컬에서 도는 서버도 사용자가 방문한 다른 웹사이트의 공격 대상이 될 수 있다.
모든 요청이 이 미들웨어를 먼저 거친다.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from figurevault.config import SHOP_HOST
from figurevault.views.error_view import render_error

logger = logging.getLogger("figurevault")

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# 스크립트와 스타일은 자체 파일만, 이미지는 자체 파일과 샵만 허용한다.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        f"img-src 'self' https://{SHOP_HOST}",
        "connect-src 'self'",
        "font-src 'self'",
        "manifest-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ]
)

_SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class LocalOnlyMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        allowed_hosts: Iterable[str],
        allowed_origins: Iterable[str],
    ) -> None:
        self.app = app
        self.allowed_hosts = frozenset(allowed_hosts)
        self.allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            # 웹소켓은 쓰지 않는다. 연결을 받지 않고 닫는다.
            await send({"type": "websocket.close", "code": 1008})
            return

        is_api = scope["path"].startswith("/api")

        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in _SECURITY_HEADERS.items():
                    headers[name] = value
                # API 응답은 저장하지 않고, 화면 파일은 쓸 때마다 바뀌었는지 확인한다.
                headers["Cache-Control"] = "no-store" if is_api else "no-cache"
            await send(message)

        if not self._is_allowed(scope):
            await render_error("forbidden")(scope, receive, send_with_headers)
            return
        try:
            await self.app(scope, receive, send_with_headers)
        except Exception as exc:
            # 처리하지 못한 오류의 응답도 보호 헤더를 달고 나가게 여기서 보낸다.
            if started:
                raise
            if not is_api and isinstance(exc, OSError):
                # 화면 파일 주소에 파일 이름으로 쓸 수 없는 글자가 든 경우 등.
                response = PlainTextResponse("찾을 수 없는 주소입니다.", status_code=404)
            else:
                # 자세한 내용은 실행 창에만 남기고 응답에는 넣지 않는다.
                logger.error("처리하지 못한 오류", exc_info=exc)
                response = render_error("internal_error")
            await response(scope, receive, send_with_headers)

    def _is_allowed(self, scope: Scope) -> bool:
        headers = Headers(scope=scope)
        # 다른 이름으로 이 서버에 닿게 만든 요청(DNS 리바인딩)을 막는다.
        if headers.get("host", "").lower() not in self.allowed_hosts:
            return False
        if scope["method"] in _SAFE_METHODS:
            return True
        # 데이터를 바꾸는 요청은 이 도구의 화면에서 보낸 것만 받는다. Origin이 없어도 거절한다.
        return headers.get("origin") in self.allowed_origins
