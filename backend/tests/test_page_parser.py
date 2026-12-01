from __future__ import annotations

import json

import pytest

from figurevault.errors import ParseFailed
from figurevault.services.page_parser import parse_product_page
from tests.pages import (
    BALANCE,
    DEPOSIT,
    FULL_PAYMENT,
    IN_STOCK,
    OUT_OF_STOCK,
    product_group,
    product_page,
    single_product,
)


def test_plain_product() -> None:
    info = parse_product_page(
        product_page(1001, name="[입고완료] 시험용 피규어", price=32_900), 1001
    )

    assert info.product_no == 1001
    assert info.name == "[입고완료] 시험용 피규어"
    assert info.image_url == "https://maniahouse.co.kr/web/product/big/202611/sample.jpg"
    assert info.price == 32_900
    assert info.sold_out is False


def test_preorder_records_full_payment_not_deposit() -> None:
    """예약 상품은 예약금·잔금 옵션이 있어도 전액결제 금액만 기록한다."""
    group = product_group(
        "예약 상품",
        [
            (DEPOSIT, 55_000, IN_STOCK),
            (BALANCE, 444_000, IN_STOCK),
            (FULL_PAYMENT, 499_000, IN_STOCK),
        ],
    )
    info = parse_product_page(product_page(2002, price=499_000, json_ld=group), 2002)

    assert info.price == 499_000
    assert info.sold_out is False


def test_sold_out_when_every_option_is_out_of_stock() -> None:
    group = product_group(
        "예약 상품",
        [
            (DEPOSIT, 55_000, OUT_OF_STOCK),
            (BALANCE, 444_000, OUT_OF_STOCK),
            (FULL_PAYMENT, 499_000, OUT_OF_STOCK),
        ],
    )
    info = parse_product_page(
        product_page(2002, price=499_000, json_ld=group, soldout_flag="T"), 2002
    )

    assert info.sold_out is True
    assert info.price == 499_000


def test_not_sold_out_while_one_option_remains() -> None:
    group = product_group(
        "예약 상품", [(DEPOSIT, 55_000, OUT_OF_STOCK), (FULL_PAYMENT, 499_000, IN_STOCK)]
    )
    info = parse_product_page(product_page(2002, price=499_000, json_ld=group), 2002)

    assert info.sold_out is False


def test_sold_out_single_product() -> None:
    info = parse_product_page(product_page(1001, availability=OUT_OF_STOCK), 1001)

    assert info.sold_out is True


def test_discounted_product_records_sale_price() -> None:
    info = parse_product_page(product_page(3003, price=405_000, sale_price=345_000), 3003)

    assert info.price == 345_000


def test_falls_back_to_soldout_flag_without_structured_data() -> None:
    sold = parse_product_page(product_page(1001, json_ld=None, soldout_flag="T"), 1001)
    available = parse_product_page(product_page(1001, json_ld=None, soldout_flag="F"), 1001)

    assert sold.sold_out is True
    assert available.sold_out is False


def test_fails_when_stock_cannot_be_read() -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, json_ld=None, soldout_flag=None), 1001)


def test_fails_on_unknown_availability() -> None:
    page = product_page(1001, availability="https://schema.org/SomethingNew")
    with pytest.raises(ParseFailed):
        parse_product_page(page, 1001)


def test_broken_structured_data_is_skipped() -> None:
    page = product_page(1001, json_ld=None, soldout_flag="F").replace(
        "</body>", '<script type="application/ld+json">{not json</script></body>'
    )
    assert parse_product_page(page, 1001).sold_out is False


def test_fails_when_page_is_for_another_product() -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, page_product_no=9999), 1001)


def test_fails_without_product_meta() -> None:
    with pytest.raises(ParseFailed):
        parse_product_page("<html><head><title>카페24</title></head><body></body></html>", 1001)


@pytest.mark.parametrize(
    "price",
    [None, 0, -1, 10_000_001, "32,900", "32900.5", "abc", "", "３２９００"],
)
def test_fails_on_missing_or_out_of_range_price(price) -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, price=price), 1001)


def test_price_range_boundaries() -> None:
    assert parse_product_page(product_page(1001, price=1), 1001).price == 1
    assert parse_product_page(product_page(1001, price=10_000_000), 1001).price == 10_000_000


def test_fails_on_unreadable_sale_price() -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, price=100_000, sale_price="할인"), 1001)


def test_fails_on_other_currency() -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, currency="JPY"), 1001)


def test_fails_without_name() -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, name="   "), 1001)


def test_name_is_plain_text_and_bounded() -> None:
    info = parse_product_page(
        product_page(1001, name='<img src=x onerror="alert(1)">  이름\n둘째 줄'), 1001
    )
    assert info.name == '<img src=x onerror="alert(1)"> 이름 둘째 줄'

    long_name = parse_product_page(product_page(1001, name="가" * 500), 1001).name
    assert len(long_name) == 200


@pytest.mark.parametrize(
    "image",
    [
        None,
        "http://maniahouse.co.kr/web/product/big/a.jpg",
        "https://example.com/a.jpg",
        "https://maniahouse.co.kr.example.com/a.jpg",
        "https://user@maniahouse.co.kr/a.jpg",
        "https://maniahouse.co.kr:8443/a.jpg",
        "//maniahouse.co.kr/a.jpg",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "https://maniahouse.co.kr/a b.jpg",
        "https://maniahouse.co.kr/" + "a" * 600,
    ],
)
def test_image_from_elsewhere_is_dropped_but_product_registers(image) -> None:
    info = parse_product_page(product_page(1001, image=image), 1001)

    assert info.image_url is None
    assert info.price == 100_000


def test_image_host_with_lookalike_letter_is_dropped() -> None:
    # K 자리에 켈빈 기호(U+212A). 소문자로 바꾸면 k가 되는 글자다.
    image = "https://maniahouse.co.Kr/a.jpg"

    assert parse_product_page(product_page(1001, image=image), 1001).image_url is None


def test_price_without_sale_price_meta() -> None:
    info = parse_product_page(product_page(1001, price=72_000, sale_meta=False), 1001)

    assert info.price == 72_000


# --- 값이 어긋나거나 여러 개일 때는 고르지 않고 실패한다 ---


@pytest.mark.parametrize(
    "extra",
    [
        '<meta property="product:price:amount" content="1" />',
        '<meta property="product:sale_price:amount" content="1" />',
        '<meta property="product:productId" content="9999" />',
        '<meta property="og:title" content="다른 이름" />',
    ],
)
def test_fails_when_a_meta_tag_repeats_with_another_value(extra: str) -> None:
    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, extra_head=extra), 1001)


def test_same_meta_tag_repeated_with_the_same_value_is_fine() -> None:
    extra = '<meta property="product:price:amount" content="100000" />'

    assert parse_product_page(product_page(1001, extra_head=extra), 1001).price == 100_000


def test_fails_when_structured_data_has_two_products() -> None:
    """관련 상품 같은 다른 상품의 재고를 이 상품의 것으로 읽지 않는다."""
    other = json.dumps(single_product("다른 상품", 5_000, IN_STOCK))
    page = product_page(
        1001,
        availability=OUT_OF_STOCK,
        extra_body=f'<script type="application/ld+json">{other}</script>',
    )

    with pytest.raises(ParseFailed):
        parse_product_page(page, 1001)


def test_reads_product_inside_graph() -> None:
    wrapped = {
        "@context": "https://schema.org",
        "@graph": [single_product("상품", 1, OUT_OF_STOCK)],
    }

    info = parse_product_page(product_page(1001, json_ld=wrapped, soldout_flag="F"), 1001)

    assert info.sold_out is True


def test_reads_product_with_type_list() -> None:
    product = single_product("상품", 1, OUT_OF_STOCK)
    product["@type"] = ["Product", "Thing"]

    info = parse_product_page(product_page(1001, json_ld=product, soldout_flag="F"), 1001)

    assert info.sold_out is True


def test_fails_when_product_has_no_availability() -> None:
    product = single_product("상품", 1)
    del product["offers"]["availability"]

    with pytest.raises(ParseFailed):
        parse_product_page(product_page(1001, json_ld=product, soldout_flag="F"), 1001)


def test_soldout_flag_outside_scripts_is_ignored() -> None:
    page = product_page(
        1001,
        json_ld=None,
        soldout_flag=None,
        extra_body=(
            "<!-- <script>var is_soldout_icon = 'T';</script> --><p>var is_soldout_icon = 'T';</p>"
        ),
    )

    with pytest.raises(ParseFailed):
        parse_product_page(page, 1001)


# --- 해석기가 감당하지 못하는 내용도 ParseFailed로 끝난다 ---


@pytest.mark.parametrize(
    "extra_body",
    [
        '<script type="application/ld+json">' + "[" * 100_000 + "]" * 100_000 + "</script>",
        "<![foo[ x ]]>",
        "<![1",
    ],
)
def test_hostile_content_never_escapes_as_another_error(extra_body: str) -> None:
    page = product_page(1001, extra_body=extra_body)

    try:
        info = parse_product_page(page, 1001)
    except ParseFailed:
        return
    assert info.price == 100_000
