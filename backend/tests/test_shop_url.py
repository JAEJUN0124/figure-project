from __future__ import annotations

import pytest

from figurevault.errors import InvalidShopUrl, InvalidValue
from figurevault.services.shop_url import (
    build_product_url,
    build_search_url,
    extract_product_no,
    normalize_keyword,
)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://maniahouse.co.kr/product/detail.html?product_no=26813", 26813),
        (
            "https://maniahouse.co.kr/product/detail.html?product_no=14784&cate_no=46&display_group=1",
            14784,
        ),
        ("https://maniahouse.co.kr/product/detail.html?cate_no=46&product_no=7", 7),
        ("https://maniahouse.co.kr/product/sample-name/22764/", 22764),
        ("https://maniahouse.co.kr/product/sample-name/22764", 22764),
        ("https://maniahouse.co.kr/product/sample-name/22764/category/45/display/1/", 22764),
        ("https://maniahouse.co.kr/product/예약판매-한글-이름/26408/", 26408),
        ("https://maniahouse.co.kr/product/%EC%98%88%EC%95%BD/26408/", 26408),
        ("https://MANIAHOUSE.co.kr/product/detail.html?product_no=5", 5),
        ("  https://maniahouse.co.kr/product/detail.html?product_no=5\n", 5),
        ("https://maniahouse.co.kr/product/detail.html?product_no=5#detail", 5),
    ],
)
def test_extracts_product_number(url: str, expected: int) -> None:
    assert extract_product_no(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "maniahouse.co.kr/product/detail.html?product_no=5",
        "http://maniahouse.co.kr/product/detail.html?product_no=5",
        "ftp://maniahouse.co.kr/product/detail.html?product_no=5",
        "javascript:alert(1)",
        # 다른 호스트
        "https://example.com/product/detail.html?product_no=5",
        "https://www.maniahouse.co.kr/product/detail.html?product_no=5",
        "https://m.maniahouse.co.kr/product/detail.html?product_no=5",
        "https://maniahouse.co.kr.example.com/product/detail.html?product_no=5",
        "https://example.com/maniahouse.co.kr/product/detail.html?product_no=5",
        "https://maniahouse.co.kr./product/detail.html?product_no=5",
        # 계정 정보, 포트
        "https://maniahouse.co.kr@example.com/product/detail.html?product_no=5",
        "https://user:pw@maniahouse.co.kr/product/detail.html?product_no=5",
        "https://user@maniahouse.co.kr/product/detail.html?product_no=5",
        "https://maniahouse.co.kr:443/product/detail.html?product_no=5",
        "https://maniahouse.co.kr:8443/product/detail.html?product_no=5",
        "https://maniahouse.co.kr:/product/detail.html?product_no=5",
        # 내부망 주소
        "https://127.0.0.1/product/detail.html?product_no=5",
        "https://169.254.169.254/product/detail.html?product_no=5",
        "https://[::1]/product/detail.html?product_no=5",
        # 상품 주소가 아닌 경로
        "https://maniahouse.co.kr/",
        "https://maniahouse.co.kr/product/list.html?cate_no=45",
        "https://maniahouse.co.kr/board/product/read.html?product_no=5",
        "https://maniahouse.co.kr/member/login.html?product_no=5",
        "https://maniahouse.co.kr/product/detail.html",
        "https://maniahouse.co.kr/product/sample-name/",
        # 상품 번호가 숫자가 아니거나 범위를 벗어남
        "https://maniahouse.co.kr/product/detail.html?product_no=abc",
        "https://maniahouse.co.kr/product/detail.html?product_no=-5",
        "https://maniahouse.co.kr/product/detail.html?product_no=5.0",
        "https://maniahouse.co.kr/product/detail.html?product_no=0",
        "https://maniahouse.co.kr/product/detail.html?product_no=",
        "https://maniahouse.co.kr/product/detail.html?product_no=5&product_no=6",
        "https://maniahouse.co.kr/product/detail.html?product_no=12345678901",
        "https://maniahouse.co.kr/product/detail.html?product_no=５",
        "https://maniahouse.co.kr/product/sample-name/abc/",
        "https://maniahouse.co.kr/product/detail.html?product_no=5%0A",
        # 브라우저에서는 다른 주소가 되는 경로
        "https://maniahouse.co.kr/product/x/5/../../../member/login.html",
        "https://maniahouse.co.kr/product/x/5/%2e%2e/%2e%2e/member/login.html",
        "https://maniahouse.co.kr/product/./x/5/",
        # 소문자로 바꾸면 k가 되는 켈빈 기호(U+212A)가 든 호스트
        "https://maniahouse.co.Kr/product/detail.html?product_no=5",
        # 섞여 들어간 문자
        "https://maniahouse.co.kr\\@example.com/product/detail.html?product_no=5",
        "https://maniahouse.co.kr/product/detail.html?product_no=5 6",
        "https://maniahouse.co.kr/product/detail.html?product_no=5\t6",
        "https://maniahouse.co.kr/pro\nduct/detail.html?product_no=5",
        "https://maniahouse.co.kr/" + "a" * 2100,
    ],
)
def test_rejects_other_urls(url: str) -> None:
    with pytest.raises(InvalidShopUrl):
        extract_product_no(url)


def test_rejects_non_string() -> None:
    with pytest.raises(InvalidShopUrl):
        extract_product_no(None)  # type: ignore[arg-type]


def test_request_url_has_one_fixed_form() -> None:
    assert (
        build_product_url(26813) == "https://maniahouse.co.kr/product/detail.html?product_no=26813"
    )


def test_request_url_ignores_everything_but_the_number() -> None:
    pasted = "https://maniahouse.co.kr/product/x/26813/category/1/display/2/?utm=1#frag"
    assert (
        build_product_url(extract_product_no(pasted))
        == "https://maniahouse.co.kr/product/detail.html?product_no=26813"
    )


@pytest.mark.parametrize("value", [0, -1, True, "5", 5.0, None])
def test_request_url_needs_positive_integer(value) -> None:
    with pytest.raises(ValueError):
        build_product_url(value)


# --- 검색 주소 ---


def test_search_url_is_fixed_and_carries_only_the_keyword() -> None:
    assert (
        build_search_url("넨도로이드 미쿠") == "https://maniahouse.co.kr/product/search.html"
        "?keyword=%EB%84%A8%EB%8F%84%EB%A1%9C%EC%9D%B4%EB%93%9C%20%EB%AF%B8%EC%BF%A0"
    )


def test_search_keyword_cannot_add_other_query_values_or_paths() -> None:
    url = build_search_url("a&page=9#x/../y?z=1")

    assert url == (
        "https://maniahouse.co.kr/product/search.html?keyword=a%26page%3D9%23x%2F..%2Fy%3Fz%3D1"
    )


def test_keyword_spaces_are_trimmed_and_collapsed() -> None:
    assert normalize_keyword("  넨도로이드 \t  미쿠\n") == "넨도로이드 미쿠"


@pytest.mark.parametrize("keyword", ["", "   ", "\n\t", "가" * 51, "a\x00b", "a\x7fb", None, 5])
def test_unusable_keywords_are_rejected(keyword) -> None:
    with pytest.raises(InvalidValue):
        build_search_url(keyword)


def test_keyword_at_the_length_limit_is_accepted() -> None:
    assert normalize_keyword("가" * 50) == "가" * 50
