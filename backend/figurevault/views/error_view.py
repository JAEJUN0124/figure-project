"""오류 응답의 모양과 문구 (docs/api.md 7장).

문구는 화면에 그대로 보여 줄 수 있는 문장이다. 내부 경로나 스택 정보를 넣지 않는다.
"""

from __future__ import annotations

from starlette.responses import JSONResponse

# 코드 -> (HTTP 상태, 문구)
_ERRORS: dict[str, tuple[int, str]] = {
    "invalid_url": (
        400,
        "매니아하우스 상품 주소가 아닙니다. 상품 페이지의 주소를 붙여 넣어 주세요.",
    ),
    "duplicate_item": (409, "이미 등록한 상품입니다."),
    "tracking_limit": (
        409,
        "추적할 수 있는 상품은 50개까지입니다. 다른 상품의 추적을 끈 뒤 다시 시도해 주세요.",
    ),
    "product_not_found": (404, "샵에서 이 상품을 찾을 수 없습니다. 주소를 확인해 주세요."),
    "item_not_found": (404, "상품을 찾을 수 없습니다. 목록을 새로 고쳐 주세요."),
    "purchase_not_found": (404, "결제 기록을 찾을 수 없습니다. 화면을 새로 고쳐 주세요."),
    "purchase_limit": (409, "결제 기록은 상품마다 50건까지 적을 수 있습니다."),
    "daily_limit": (
        429,
        "오늘 샵에 보낼 수 있는 요청을 모두 썼습니다. 내일 다시 시도해 주세요.",
    ),
    "shop_refused": (
        503,
        "샵이 요청을 거절해 오늘은 수집을 멈췄습니다. 내일 다시 시도해 주세요.",
    ),
    "collection_halted": (
        503,
        "샵이 3일 연속 요청을 거절해 수집을 중지했습니다. 통계 화면에서 다시 켤 수 있습니다.",
    ),
    "fetch_failed": (
        502,
        "샵에서 상품 정보를 가져오지 못했습니다. 잠시 뒤 다시 시도해 주세요.",
    ),
    "parse_failed": (
        502,
        "상품 페이지에서 가격을 읽지 못했습니다. 샵 페이지 구조가 바뀌었을 수 있습니다.",
    ),
    "search_parse_failed": (
        502,
        "검색 결과를 읽지 못했습니다. 상품 주소를 붙여 넣어 등록해 주세요.",
    ),
    "invalid_backup": (
        422,
        "백업 파일을 읽지 못했습니다. FigureVault에서 받은 백업 파일인지 확인해 주세요.",
    ),
    "backup_too_new": (
        422,
        "더 새 버전의 FigureVault에서 받은 백업 파일입니다. "
        "프로그램을 새 버전으로 바꾼 뒤 다시 시도해 주세요.",
    ),
    "backup_too_large": (413, "백업 파일이 너무 큽니다."),
    "not_available": (409, "지금 실행 방식에서는 쓸 수 없는 설정입니다."),
    "validation_error": (422, "입력한 값을 확인해 주세요."),
    "forbidden": (403, "허용되지 않은 요청입니다."),
    "not_found": (404, "요청한 주소를 찾을 수 없습니다."),
    "method_not_allowed": (405, "허용되지 않은 요청 방식입니다."),
    "internal_error": (500, "처리 중 문제가 생겼습니다. 다시 시도해 주세요."),
}


def error_body(code: str) -> tuple[int, dict]:
    status, message = _ERRORS.get(code, _ERRORS["internal_error"])
    if code not in _ERRORS:
        code = "internal_error"
    return status, {"error": {"code": code, "message": message}}


def render_error(code: str) -> JSONResponse:
    status, body = error_body(code)
    return JSONResponse(status_code=status, content=body)
