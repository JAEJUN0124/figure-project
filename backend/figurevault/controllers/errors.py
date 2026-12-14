"""오류를 API 정의의 오류 응답으로 바꾼다."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse, Response

from figurevault.errors import AppError
from figurevault.views.error_view import render_error

logger = logging.getLogger("figurevault")

# 400은 본문을 읽지 못했을 때(글자 인코딩이 틀린 본문 등) 프레임워크가 낸다.
_STATUS_CODES = {
    400: "validation_error",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError) -> Response:
        if exc.detail:
            logger.info("%s: %s", exc.code, exc.detail)
        return render_error(exc.code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, _exc: RequestValidationError) -> Response:
        return render_error("validation_error")

    @app.exception_handler(HTTPException)
    async def _http_error(request: Request, exc: HTTPException) -> Response:
        if request.url.path.startswith("/api/") or request.url.path == "/api":
            return render_error(_STATUS_CODES.get(exc.status_code, "internal_error"))
        # 화면 파일 요청의 오류는 짧은 글로만 답한다.
        if exc.status_code == 404:
            return PlainTextResponse("찾을 수 없는 주소입니다.", status_code=404)
        return PlainTextResponse("요청을 처리할 수 없습니다.", status_code=exc.status_code)

    # 그 밖의 오류는 보호 미들웨어(security.py)가 받아 internal_error로 답한다.
