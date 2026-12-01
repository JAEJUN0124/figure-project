"""검색 결과 페이지 해석 (README 5.1).

결과 줄마다 상품 번호, 상품명, 이미지 주소, 표시 가격을 읽는다. 여기서 읽은 가격은
화면에 참고로만 보여 주고 저장하지 않는다. 기록하는 가격은 등록할 때 상품 페이지에서 읽는다.
결과가 없다는 표시도 결과 줄도 찾지 못하면 추정하지 않고 SearchParseFailed를 낸다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup, Tag

from figurevault.config import NAME_MAX_LENGTH, PRICE_MAX, PRICE_MIN, SEARCH_RESULT_LIMIT
from figurevault.errors import AppError, SearchParseFailed
from figurevault.services.page_parser import safe_image_url

_ITEM_ID = re.compile(r"anchorBoxId_([0-9]{1,9})")
_LINKED_PRODUCT_NO = re.compile(r"[?&]product_no=([0-9]{1,9})(?:&|#|$)")
_PRICE_TEXT = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,9})원")
_COUNT_TEXT = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,9}")
_HIDDEN_CLASS = "displaynone"


@dataclass(frozen=True)
class SearchHit:
    product_no: int
    name: str
    image_url: str | None
    price: int | None


@dataclass(frozen=True)
class SearchPage:
    """검색 결과 첫 페이지. `total`은 샵이 알려 준 전체 결과 수이고 읽지 못하면 None이다."""

    total: int | None
    hits: list[SearchHit]


def parse_search_page(html: str) -> SearchPage:
    try:
        return _parse(html)
    except AppError:
        raise
    except Exception as exc:
        # 해석기가 받아들이지 못하는 내용 등.
        raise SearchParseFailed(f"해석 중 오류: {type(exc).__name__}") from None


def _parse(html: str) -> SearchPage:
    soup = BeautifulSoup(html, "html.parser")
    total = _read_total(soup)

    rows = [
        (tag, match)
        for tag in soup.find_all("li")
        if (match := _ITEM_ID.fullmatch(tag.get("id") or "")) is not None
    ]
    hits: list[SearchHit] = []
    seen: set[int] = set()
    for tag, match in rows:
        hit = _read_hit(tag, int(match.group(1)))
        if hit is None or hit.product_no in seen:
            continue
        seen.add(hit.product_no)
        hits.append(hit)
        if len(hits) >= SEARCH_RESULT_LIMIT:
            break

    if hits:
        # 전체 수가 읽은 줄 수보다 작으면 믿을 수 없는 값이다.
        if total is not None and total < len(hits):
            total = None
        return SearchPage(total=total, hits=hits)
    if rows:
        raise SearchParseFailed("검색 결과 줄을 읽지 못함")
    if total == 0 or _no_data_shown(soup):
        return SearchPage(total=0, hits=[])
    raise SearchParseFailed("검색 결과를 찾지 못함")


def _read_hit(tag: Tag, product_no: int) -> SearchHit | None:
    """결과 한 줄. 상품 번호가 어긋나거나 이름이 없으면 그 줄은 버린다."""
    if product_no <= 0:
        return None
    linked = {
        int(found)
        for link in tag.find_all("a")
        for found in _LINKED_PRODUCT_NO.findall(link.get("href") or "")
    }
    if linked and product_no not in linked:
        return None

    name_tag = tag.find("p", class_="name")
    if name_tag is None:
        return None
    name = " ".join(name_tag.get_text(" ").split())[:NAME_MAX_LENGTH].strip()
    if not name:
        return None

    return SearchHit(
        product_no=product_no,
        name=name,
        image_url=_read_image(tag),
        price=_read_price(tag),
    )


def _read_image(tag: Tag) -> str | None:
    image = tag.find("img", class_="thumb")
    if image is None:
        return None
    source = image.get("src")
    if not isinstance(source, str):
        return None
    source = source.strip()
    # 샵은 이미지 주소를 프로토콜 없이 적는다.
    if source.startswith("//"):
        source = "https:" + source
    return safe_image_url(source)


def _read_price(tag: Tag) -> int | None:
    for cell in tag.find_all("strong", class_="grid"):
        if _HIDDEN_CLASS in (cell.get("class") or []):
            continue
        match = _PRICE_TEXT.fullmatch("".join(cell.get_text().split()))
        if match is None:
            continue
        value = int(match.group(1).replace(",", ""))
        return value if PRICE_MIN <= value <= PRICE_MAX else None
    return None


def _read_total(soup: BeautifulSoup) -> int | None:
    record = soup.find("p", class_="record")
    number = record.find("strong") if record is not None else None
    if number is None:
        return None
    text = number.get_text().strip()
    if not _COUNT_TEXT.fullmatch(text):
        return None
    return int(text.replace(",", ""))


def _no_data_shown(soup: BeautifulSoup) -> bool:
    """샵은 `검색결과가 없습니다` 문단을 늘 넣어 두고, 결과가 있을 때만 숨긴다."""
    marker = soup.find("p", class_="noData")
    return marker is not None and _HIDDEN_CLASS not in (marker.get("class") or [])
