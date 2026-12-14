"""도구 안에서 쓰는 오류.

`code`는 API 정의(docs/api.md 7장)의 오류 코드와 같다. 화면에 보일 문구와 HTTP 상태는
뷰(views/error_view.py)가 정한다.
"""

from __future__ import annotations


class AppError(Exception):
    code = "internal_error"

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail or self.code)
        # 기록과 테스트에만 쓰는 내부 설명. 응답에는 넣지 않는다.
        self.detail = detail


class InvalidShopUrl(AppError):
    code = "invalid_url"


class DuplicateItem(AppError):
    code = "duplicate_item"


class TrackingLimitReached(AppError):
    code = "tracking_limit"


class ItemNotFound(AppError):
    code = "item_not_found"


class PurchaseNotFound(AppError):
    code = "purchase_not_found"


class PurchaseLimitReached(AppError):
    code = "purchase_limit"


class InvalidBackup(AppError):
    """백업 파일의 형식이나 값이 맞지 않음. 어느 값인지는 `detail`에만 남긴다."""

    code = "invalid_backup"


class BackupTooNew(AppError):
    code = "backup_too_new"


class BackupTooLarge(AppError):
    code = "backup_too_large"


class NotAvailable(AppError):
    """지금 실행 방식에서는 쓸 수 없는 설정."""

    code = "not_available"


class ProductNotFound(AppError):
    code = "product_not_found"


class DailyLimitReached(AppError):
    code = "daily_limit"


class ShopRefused(AppError):
    code = "shop_refused"


class CollectionHalted(AppError):
    """샵이 여러 날 연속 거절해, 사용자가 풀 때까지 샵에 요청을 보내지 않는 상태."""

    code = "collection_halted"


class FetchFailed(AppError):
    code = "fetch_failed"


class ShopUnreachable(FetchFailed):
    """샵에 연결하지 못함(네트워크 끊김 등). 요청이 샵에 닿지 않았다. 화면 문구는 같다."""


class ParseFailed(AppError):
    code = "parse_failed"


class SearchParseFailed(ParseFailed):
    """검색 결과 페이지를 읽지 못함. 화면 문구가 상품 페이지의 경우와 다르다."""

    code = "search_parse_failed"


class InvalidValue(AppError):
    code = "validation_error"
