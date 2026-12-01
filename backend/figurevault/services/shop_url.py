"""상품 주소 검증과 샵에 요청할 주소 (README 9.1).

사용자가 붙여 넣은 주소는 요청에 쓰지 않는다. 주소에서 상품 번호만 뽑고,
요청할 주소는 고정된 형식으로 여기서 만든다. 검색어도 값으로만 넣는다.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

from figurevault.config import SEARCH_KEYWORD_MAX_LENGTH, SHOP_HOST
from figurevault.errors import InvalidShopUrl, InvalidValue

URL_MAX_LENGTH = 2000
PRODUCT_NO_MAX_DIGITS = 9

_DETAIL_PATH = "/product/detail.html"
_SEARCH_PATH = "/product/search.html"
# /product/<상품명>/<번호>/ 또는 그 뒤에 category/... 가 붙은 형식
_NAMED_PATH = re.compile(r"/product/[^/]+/([0-9]+)(?:/.*)?")
_DIGITS = re.compile(r"[0-9]+")


def extract_product_no(url: str) -> int:
    """매니아하우스 상품 주소에서 상품 번호를 뽑는다. 형식이 다르면 InvalidShopUrl."""
    if not isinstance(url, str):
        raise InvalidShopUrl("문자열이 아님")
    url = url.strip()
    if not url or len(url) > URL_MAX_LENGTH:
        raise InvalidShopUrl("길이")
    # 제어 문자와 공백, 역슬래시가 섞인 주소는 해석 방식에 따라 다르게 읽힐 수 있다.
    if any(ch.isspace() or ord(ch) < 0x20 or ch == "\\" for ch in url):
        raise InvalidShopUrl("허용하지 않는 문자")

    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise InvalidShopUrl("해석 실패") from exc

    if parts.scheme != "https":
        raise InvalidShopUrl("프로토콜")
    if parts.username is not None or parts.password is not None or port is not None:
        raise InvalidShopUrl("계정 정보 또는 포트")
    # netloc 전체가 호스트와 같아야 한다. 끝의 점, 빈 포트(:) 같은 변형을 함께 막는다.
    # 소문자로 바꾸면 영문자가 되는 다른 문자(켈빈 기호 등)가 있어 ASCII인지 먼저 본다.
    if not parts.netloc.isascii() or parts.netloc.lower() != SHOP_HOST:
        raise InvalidShopUrl("호스트")
    # 브라우저는 .. 을 풀어 다른 주소로 가므로 상품 주소로 보지 않는다.
    if any(segment in ("..", ".") for segment in unquote(parts.path).split("/")):
        raise InvalidShopUrl("경로")

    digits = _find_product_digits(parts.path, parts.query)
    if digits is None or len(digits) > PRODUCT_NO_MAX_DIGITS:
        raise InvalidShopUrl("상품 번호 없음")
    product_no = int(digits)
    if product_no <= 0:
        raise InvalidShopUrl("상품 번호 범위")
    return product_no


def _find_product_digits(path: str, query: str) -> str | None:
    if path == _DETAIL_PATH:
        values = parse_qs(query).get("product_no", [])
        if len(values) == 1 and _DIGITS.fullmatch(values[0]):
            return values[0]
        return None
    match = _NAMED_PATH.fullmatch(path)
    return match.group(1) if match else None


def build_product_url(product_no: int) -> str:
    """샵에 요청할 주소. 형식은 이것 하나다."""
    if isinstance(product_no, bool) or not isinstance(product_no, int) or product_no <= 0:
        raise ValueError("상품 번호는 양의 정수여야 한다")
    return f"https://{SHOP_HOST}{_DETAIL_PATH}?product_no={product_no}"


def normalize_keyword(keyword: str) -> str:
    """검색어의 앞뒤 공백을 빼고 이어진 공백을 하나로 줄인다. 쓸 수 없는 값이면 InvalidValue."""
    if not isinstance(keyword, str):
        raise InvalidValue("검색어가 문자열이 아님")
    if any((ord(ch) < 0x20 and not ch.isspace()) or ord(ch) == 0x7F for ch in keyword):
        raise InvalidValue("검색어에 제어 문자")
    cleaned = " ".join(keyword.split())
    if not cleaned or len(cleaned) > SEARCH_KEYWORD_MAX_LENGTH:
        raise InvalidValue("검색어 길이")
    return cleaned


def build_search_url(keyword: str) -> str:
    """샵의 검색 결과 첫 페이지 주소. 검색어는 쿼리 값 하나로만 들어간다."""
    cleaned = normalize_keyword(keyword)
    return f"https://{SHOP_HOST}{_SEARCH_PATH}?keyword={quote(cleaned, safe='')}"
