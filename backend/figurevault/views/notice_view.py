"""Windows 알림에 적는 글 (기획서 F-07).

수집 한 번에 알림은 한 번이다. 한 건이면 상품명과 가격을, 여러 건이면 건수를 적는다.
상품명은 샵에서 온 값이라 길이를 줄여 글자로만 넘긴다 (기획서 9.3).
"""

from __future__ import annotations

from collections.abc import Sequence

from figurevault import APP_NAME
from figurevault.models.collection import PriceEvent

NAME_MAX_LENGTH = 60
TITLE_DROP = "가격 내림"
TITLE_RESTOCK = "재입고"


def _short_name(name: str) -> str:
    cleaned = " ".join("".join(char if char.isprintable() else " " for char in name).split())
    if len(cleaned) <= NAME_MAX_LENGTH:
        return cleaned
    return cleaned[: NAME_MAX_LENGTH - 1].rstrip() + "…"


def render_notice(events: Sequence[PriceEvent]) -> tuple[str, str] | None:
    """(제목, 본문). 알릴 것이 없으면 None."""
    if not events:
        return None
    if len(events) == 1:
        event = events[0]
        kinds = [
            title
            for title, applies in ((TITLE_DROP, event.dropped_by), (TITLE_RESTOCK, event.restocked))
            if applies
        ]
        body = f"{_short_name(event.name)} {event.price:,}원"
        if event.dropped_by:
            body += f" ▼ {event.dropped_by:,}"
        return " · ".join(kinds), body

    drops = sum(1 for event in events if event.dropped_by)
    restocks = sum(1 for event in events if event.restocked)
    parts = []
    if drops:
        parts.append(f"{TITLE_DROP} {drops}")
    if restocks:
        parts.append(f"{TITLE_RESTOCK} {restocks}")
    return APP_NAME, " · ".join(parts)
