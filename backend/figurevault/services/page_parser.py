"""상품 페이지 해석 (README 5.1, 9.3).

판매가는 메타 태그에서, 품절 여부는 구조화 데이터(JSON-LD)에서 읽는다.
값을 읽지 못하거나 값이 서로 어긋나면 추정하지 않고 ParseFailed를 낸다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from figurevault.config import (
    IMAGE_URL_MAX_LENGTH,
    NAME_MAX_LENGTH,
    PRICE_MAX,
    PRICE_MIN,
    SHOP_HOST,
)
from figurevault.errors import AppError, ParseFailed

_SOLD_OUT = frozenset({"OutOfStock", "SoldOut", "Discontinued"})
_AVAILABLE = frozenset(
    {"InStock", "PreOrder", "PreSale", "BackOrder", "LimitedAvailability", "OnlineOnly"}
)
_PRODUCT_TYPES = frozenset({"Product", "ProductGroup"})
_SOLDOUT_FLAG = re.compile(r"var\s+is_soldout_icon\s*=\s*'([TF])'")
_INTEGER = re.compile(r"[0-9]{1,9}")
# 해석에 쓰는 메타 태그. 같은 이름이 서로 다른 값으로 여러 번 나오면 실패로 둔다.
_USED_META = (
    "product:productId",
    "og:title",
    "og:image",
    "product:price:amount",
    "product:price:currency",
    "product:sale_price:amount",
    "product:sale_price:currency",
)


@dataclass(frozen=True)
class ProductInfo:
    product_no: int
    name: str
    image_url: str | None
    price: int
    sold_out: bool


def parse_product_page(html: str, expected_product_no: int) -> ProductInfo:
    try:
        return _parse(html, expected_product_no)
    except AppError:
        raise
    except Exception as exc:
        # 해석기가 받아들이지 못하는 내용, 지나치게 깊이 겹친 데이터 등.
        raise ParseFailed(f"해석 중 오류: {type(exc).__name__}") from None


def _parse(html: str, expected_product_no: int) -> ProductInfo:
    soup = BeautifulSoup(html, "html.parser")
    meta = _collect_meta(soup)

    product_id = meta.get("product:productId", "")
    if product_id != str(expected_product_no):
        raise ParseFailed("응답의 상품 번호가 요청한 번호와 다름")

    name = " ".join(meta.get("og:title", "").split())[:NAME_MAX_LENGTH].strip()
    if not name:
        raise ParseFailed("상품명 없음")

    return ProductInfo(
        product_no=expected_product_no,
        name=name,
        image_url=_safe_image_url(meta.get("og:image")),
        price=_read_price(meta),
        sold_out=_read_sold_out(soup),
    )


def _collect_meta(soup: BeautifulSoup) -> dict[str, str]:
    """해석에 쓰는 메타 태그의 값."""
    found: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        key = tag.get("property")
        content = tag.get("content")
        if key not in _USED_META or not isinstance(content, str):
            continue
        value = content.strip()
        if found.setdefault(key, value) != value:
            raise ParseFailed(f"메타 태그 값이 서로 다름: {key}")
    return found


def _read_price(meta: dict[str, str]) -> int:
    """할인가가 있으면 할인가, 없으면 판매가 (README 4장)."""
    list_price = _to_price(meta.get("product:price:amount"), meta.get("product:price:currency"))
    if list_price is None:
        raise ParseFailed("판매가 없음")
    if "product:sale_price:amount" not in meta:
        return list_price
    sale_price = _to_price(
        meta.get("product:sale_price:amount"), meta.get("product:sale_price:currency")
    )
    if sale_price is None:
        raise ParseFailed("할인가를 읽지 못함")
    return sale_price


def _to_price(amount: str | None, currency: str | None) -> int | None:
    if amount is None or currency != "KRW" or not _INTEGER.fullmatch(amount):
        return None
    value = int(amount)
    if not PRICE_MIN <= value <= PRICE_MAX:
        return None
    return value


def _safe_image_url(url: str | None) -> str | None:
    """https이고 샵 도메인일 때만 저장한다. 아니면 이미지 없이 등록한다."""
    if not url or len(url) > IMAGE_URL_MAX_LENGTH or not url.isascii():
        return None
    if any(ch.isspace() or ord(ch) < 0x20 or ch in "\\\"'<>" for ch in url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc.lower() != SHOP_HOST or port is not None:
        return None
    return url


def _read_sold_out(soup: BeautifulSoup) -> bool:
    products = _products_from_json_ld(soup)
    if len(products) > 1:
        # 어느 것이 이 상품인지 고르지 않는다.
        raise ParseFailed("구조화 데이터에 상품이 여러 개")
    if products:
        states = _availability(products[0])
        if not states:
            raise ParseFailed("구조화 데이터에 재고 상태 없음")
        if any(state not in _SOLD_OUT and state not in _AVAILABLE for state in states):
            raise ParseFailed("알 수 없는 재고 상태")
        # 선택할 수 있는 옵션이 모두 품절일 때만 품절이다.
        return all(state in _SOLD_OUT for state in states)

    # 구조화 데이터에 상품이 없을 때만 페이지 스크립트의 품절 표시 값을 쓴다.
    # 스크립트 안의 글만 본다. HTML 주석이나 본문에 적힌 같은 글은 보지 않는다.
    flags: set[str] = set()
    for script in soup.find_all("script"):
        if script.get("type") in (None, "", "text/javascript"):
            flags.update(_SOLDOUT_FLAG.findall(script.string or ""))
    if len(flags) == 1:
        return flags.pop() == "T"
    raise ParseFailed("품절 여부를 읽지 못함")


def _products_from_json_ld(soup: BeautifulSoup) -> list[dict]:
    products: list[dict] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for node in _top_level_nodes(data):
            kinds = node.get("@type")
            kinds = kinds if isinstance(kinds, list) else [kinds]
            if any(kind in _PRODUCT_TYPES for kind in kinds if isinstance(kind, str)):
                products.append(node)
    return products


def _top_level_nodes(data: object) -> list[dict]:
    """문서 맨 위의 항목들. @graph로 묶여 있으면 그 안의 항목을 본다."""
    nodes: list[dict] = []
    for node in data if isinstance(data, list) else [data]:
        if not isinstance(node, dict):
            continue
        graph = node.get("@graph")
        if isinstance(graph, list):
            nodes.extend(item for item in graph if isinstance(item, dict))
        else:
            nodes.append(node)
    return nodes


def _availability(product: dict) -> list[str]:
    kinds = product.get("@type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    if "ProductGroup" in kinds:
        variants = product.get("hasVariant")
        states: list[str] = []
        for variant in variants if isinstance(variants, list) else []:
            if isinstance(variant, dict):
                states.extend(_offer_states(variant.get("offers")))
        return states
    return _offer_states(product.get("offers"))


def _offer_states(offers: object) -> list[str]:
    states: list[str] = []
    for offer in offers if isinstance(offers, list) else [offers]:
        if isinstance(offer, dict):
            availability = offer.get("availability")
            if isinstance(availability, str) and availability:
                states.append(availability.rstrip("/").rsplit("/", 1)[-1])
    return states
