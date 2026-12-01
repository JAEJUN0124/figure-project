"""검색 결과 페이지에서 상품 번호, 이름, 이미지, 표시 가격을 읽는지 확인한다."""

from __future__ import annotations

import pytest

from figurevault.errors import ParseFailed
from figurevault.services.search_parser import SearchHit, parse_search_page
from tests.pages import search_page, search_row


def test_reads_rows_in_page_order() -> None:
    page = parse_search_page(
        search_page(
            [
                search_row(26873, name="[예약판매] 시험용 피규어 A", price="79,800원"),
                search_row(26872, name="시험용 피규어 B", price="900원"),
            ],
            total="2,850",
        )
    )

    assert page.total == 2850
    assert page.hits == [
        SearchHit(
            product_no=26873,
            name="[예약판매] 시험용 피규어 A",
            image_url="https://maniahouse.co.kr/web/product/medium/202611/sample.jpg",
            price=79_800,
        ),
        SearchHit(
            product_no=26872,
            name="시험용 피규어 B",
            image_url="https://maniahouse.co.kr/web/product/medium/202611/sample.jpg",
            price=900,
        ),
    ]


def test_no_results() -> None:
    page = parse_search_page(search_page([]))

    assert page.total == 0
    assert page.hits == []


def test_no_results_marker_alone_is_enough() -> None:
    page = parse_search_page(search_page([], total=None, no_data="shown"))

    assert page.total == 0
    assert page.hits == []


def test_zero_count_alone_is_enough() -> None:
    assert parse_search_page(search_page([], total=0, no_data=None)).hits == []


@pytest.mark.parametrize(
    "html",
    [
        "",
        "<html><body><p>점검 중입니다</p></body></html>",
        # 결과가 없다는 표시가 숨겨져 있는데 결과 줄도 없다.
        search_page([], total=None, no_data="hidden"),
        # 결과 수는 있는데 줄이 없다.
        search_page([], total=12, no_data="hidden"),
    ],
)
def test_fails_when_the_page_is_not_a_readable_result(html: str) -> None:
    with pytest.raises(ParseFailed):
        parse_search_page(html)


def test_fails_when_no_row_can_be_read() -> None:
    html = search_page([search_row(1001, name=None), search_row(1002, name="  ")])

    with pytest.raises(ParseFailed) as caught:
        parse_search_page(html)

    # 화면에는 상품 페이지를 읽지 못했을 때와 다른 문구가 나간다.
    assert caught.value.code == "search_parse_failed"


def test_row_linking_to_another_product_is_skipped() -> None:
    html = search_page([search_row(1001, link_product_no=9999), search_row(1002)])

    assert [hit.product_no for hit in parse_search_page(html).hits] == [1002]


def test_repeated_product_appears_once() -> None:
    html = search_page([search_row(1001), search_row(1001), search_row(1002)])

    assert [hit.product_no for hit in parse_search_page(html).hits] == [1001, 1002]


@pytest.mark.parametrize(
    "image",
    [
        None,
        "//example.com/web/product/medium/sample.jpg",
        "http://maniahouse.co.kr/web/product/medium/sample.jpg",
        "//maniahouse.co.kr.example.com/sample.jpg",
        "javascript:alert(1)",
        "/web/product/medium/sample.jpg",
    ],
)
def test_image_from_elsewhere_is_dropped_but_row_stays(image: str | None) -> None:
    hit = parse_search_page(search_page([search_row(1001, image=image)])).hits[0]

    assert hit.product_no == 1001
    assert hit.image_url is None


@pytest.mark.parametrize("price", [None, "", "품절", "가격문의", "0원", "10,000,001원", "12,300"])
def test_unreadable_price_is_left_empty(price: str | None) -> None:
    hit = parse_search_page(search_page([search_row(1001, price=price)])).hits[0]

    assert hit.price is None


def test_name_is_plain_text_and_bounded() -> None:
    long_name = "가" * 300
    html = search_page(
        [
            search_row(1001, name="<b>굵은</b>   이름 <script>alert(1)</script>"),
            search_row(1002, name=long_name),
        ]
    )

    first, second = parse_search_page(html).hits

    assert "<" not in first.name
    assert first.name.startswith("굵은 이름")
    assert len(second.name) == 200


def test_reads_at_most_thirty_rows() -> None:
    html = search_page([search_row(1000 + n) for n in range(40)])

    assert len(parse_search_page(html).hits) == 30


@pytest.mark.parametrize("total", [None, "많음", 1])
def test_unreliable_total_is_left_empty(total) -> None:
    page = parse_search_page(search_page([search_row(1001), search_row(1002)], total=total))

    assert page.total is None
    assert len(page.hits) == 2
