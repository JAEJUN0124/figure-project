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
