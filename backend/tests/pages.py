"""시험용 상품 페이지.

2026-11-30에 확인한 매니아하우스 상품 페이지의 구조(메타 태그, JSON-LD, 품절 표시 변수)를
본떠 만든다. 샵의 실제 페이지나 상품 정보를 저장소에 넣지 않으려고 값은 모두 지어낸 것이다.
"""

from __future__ import annotations

import json
from html import escape

SHOP = "https://maniahouse.co.kr"
IN_STOCK = "https://schema.org/InStock"
OUT_OF_STOCK = "https://schema.org/OutOfStock"

FULL_PAYMENT = "전액결제"
DEPOSIT = "예약금"
BALANCE = "잔금결제"


def product_page(
    product_no: int = 1001,
    *,
    name: str = "[입고완료] 시험용 피규어",
    price: int | str | None = 100_000,
    sale_price: int | str | None = None,
    sale_meta: bool = True,
    extra_head: str = "",
    extra_body: str = "",
    currency: str = "KRW",
    image: str | None = f"{SHOP}/web/product/big/202611/sample.jpg",
    page_product_no: int | None = None,
    json_ld: dict | list | None | str = "single",
    availability: str = IN_STOCK,
    soldout_flag: str | None = "F",
) -> str:
    """상품 페이지 HTML.

    json_ld: "single"은 옵션이 없는 상품, dict나 list는 그대로 넣고, None이면 넣지 않는다.
    """
    shown_no = product_no if page_product_no is None else page_product_no
    metas = [
        '<meta charset="utf-8" />',
        f'<meta property="og:url" content="{SHOP}/product/sample/{shown_no}/" />',
        f'<meta property="og:title" content="{escape(name, quote=True)}" />',
        '<meta property="og:site_name" content="시험용 샵" />',
        '<meta property="og:type" content="product" />',
    ]
    if image is not None:
        metas.append(f'<meta property="og:image" content="{escape(image, quote=True)}" />')
    if price is not None:
        effective_sale = price if sale_price is None else sale_price
        metas += [
            f'<meta property="product:price:amount" content="{price}" />',
            f'<meta property="product:price:currency" content="{currency}" />',
        ]
        if sale_meta:
            metas += [
                f'<meta property="product:sale_price:amount" content="{effective_sale}" />',
                f'<meta property="product:sale_price:currency" content="{currency}" />',
            ]
    metas += [
        f'<meta property="product:productId" content="{shown_no}" />',
        f'<meta property="product:retailer_item_id" content="{shown_no}" />',
    ]

    scripts = []
    if json_ld == "single":
        json_ld = single_product(name, price if isinstance(price, int) else 0, availability)
    if json_ld is not None:
        scripts.append(
            '<script type="application/ld+json">'
            + json.dumps(json_ld, ensure_ascii=False)
            + "</script>"
        )
    # 실제 페이지에는 샵 정보(Organization, WebSite)가 목록 형태로 함께 들어 있다.
    scripts.append(
        '<script type="application/ld+json">'
        + json.dumps([{"@type": "Organization", "name": "시험용 샵"}, {"@type": "WebSite"}])
        + "</script>"
    )
    if soldout_flag is not None:
        scripts.append(
            f"<script>var product_price = '0';var is_soldout_icon = '{soldout_flag}';</script>"
        )

    return (
        "<!DOCTYPE html><html><head>"
        + "".join(metas)
        + extra_head
        + "<title>시험용 샵</title></head><body>"
        + "".join(scripts)
        + extra_body
        + "</body></html>"
    )


def single_product(name: str, price: int, availability: str = IN_STOCK) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": name,
        "offers": {
            "@type": "Offer",
            "priceCurrency": "KRW",
            "price": price,
            "availability": availability,
        },
    }


def product_group(name: str, variants: list[tuple[str, int, str]]) -> dict:
    """결제 방법 옵션이 있는 상품. variants는 (옵션 이름, 금액, 재고 상태)."""
    return {
        "@context": "https://schema.org",
        "@type": "ProductGroup",
        "name": name,
        "variesBy": ["결제방법선택"],
        "hasVariant": [
            {
                "@type": "Product",
                "name": f"{name} {label}",
                "additionalProperty": [
                    {"@type": "PropertyValue", "name": "결제방법선택", "value": label}
                ],
                "offers": {
                    "@type": "Offer",
                    "priceCurrency": "KRW",
                    "price": amount,
                    "availability": state,
                },
            }
            for label, amount, state in variants
        ],
    }


SEARCH_IMAGE = "//maniahouse.co.kr/web/product/medium/202611/sample.jpg"


def search_row(
    product_no: int = 1001,
    *,
    name: str | None = "[예약판매] 시험용 피규어",
    price: str | None = "12,300원",
    image: str | None = SEARCH_IMAGE,
    link_product_no: int | None = None,
) -> str:
    """검색 결과 한 줄. 2026-12-01에 확인한 매니아하우스 검색 페이지의 구조를 본떴다."""
    href = f"/product/detail.html?product_no={link_product_no or product_no}&amp;cate_no=45"
    parts = [f'<li id="anchorBoxId_{product_no}" class="item xans-record-"><div class="box">']
    if image is not None:
        parts.append(
            f'<a href="{href}"><img src="{escape(image, quote=True)}" alt="" class="thumb"/></a>'
        )
    parts.append('<div class="status"><div class="icon"><img src="/web/upload/icon.gif" alt="" />')
    parts.append("</div></div>")
    if name is not None:
        parts.append(
            f'<p class="name"><a href="{href}"><span style="font-size:12px;">{name}</span></a></p>'
        )
    parts.append('<span class="grid displaynone"></span>')
    if price is not None:
        parts.append(f'<strong class="grid" >{price} </strong>')
    parts.append('<strong class="grid"> </strong><span class="grid">시험용 제조사</span>')
    parts.append("</div></li>")
    return "".join(parts)


def search_page(
    rows: list[str] | None = None,
    *,
    total: int | str | None = "auto",
    no_data: str | None = "auto",
) -> str:
    """검색 결과 페이지 HTML.

    total: "auto"는 줄 수, None이면 결과 수 문단을 넣지 않는다.
    no_data: "auto"는 줄이 없을 때만 보이게, "shown"·"hidden"은 그대로, None이면 넣지 않는다.
    """
    rows = [search_row(1001), search_row(1002)] if rows is None else rows
    shown_total = len(rows) if total == "auto" else total
    if no_data == "auto":
        no_data = "hidden" if rows else "shown"

    body = [
        # 실제 페이지에는 메뉴와 공지에도 li가 있다.
        '<ul><li class="xans-record-"><a href="/product/list.html?cate_no=45">예약</a></li></ul>'
    ]
    if shown_total is not None:
        body.append(
            '<div class="searchResult"><p class="record">총 '
            f"<strong>{shown_total}</strong> 개 의 상품이 검색되었습니다.</p></div>"
        )
    if no_data is not None:
        hidden = "displaynone" if no_data == "hidden" else ""
        body.append(f'<p class="noData {hidden}">검색결과가 없습니다.</p>')
    if rows:
        body.append(
            '<div class="xans-element- xans-search xans-search-result">'
            '<ul class="prdList column4">' + "".join(rows) + "</ul></div>"
        )
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8" /><title>시험용 샵</title></head><body>'
        + "".join(body)
        + "</body></html>"
    )
