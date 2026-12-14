"""백업과 되돌리기 (기획서 F-06, docs/api.md 6장).

기록 전체를 JSON 문서 하나로 내보내고, 그 문서로 지금 기록을 바꾼다.

백업 파일은 바깥에서 온 값으로 본다. 남이 만든 파일을 넣을 수 있기 때문이다. DB 파일을 그대로
바꿔 끼우지 않고, 값을 하나씩 수집할 때와 같은 기준으로 검증한 뒤에 넣는다. 하나라도 어긋나면
아무것도 바꾸지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session, sessionmaker

from figurevault import APP_NAME, __version__
from figurevault.config import (
    BACKUP_FORMAT,
    BACKUP_MAX_ITEMS,
    BACKUP_MAX_PRICES_PER_ITEM,
    CONSECUTIVE_FAILURES_MAX,
    MAX_TRACKED_ITEMS,
    NAME_MAX_LENGTH,
    PRICE_MAX,
    PRICE_MIN,
    PRODUCT_NO_MAX,
    PURCHASE_DATE_MIN,
    PURCHASE_PRICE_MAX,
    PURCHASES_PER_ITEM_MAX,
    QUANTITY_MAX,
    QUANTITY_MIN,
)
from figurevault.db import utcnow
from figurevault.errors import BackupTooNew, InvalidBackup
from figurevault.localtime import local_date
from figurevault.models.item import Item, ItemStatus
from figurevault.models.price_snapshot import PriceSnapshot
from figurevault.models.purchase import Purchase
from figurevault.services.page_parser import safe_image_url

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# 숫자는 0~9만 받는다. `\d`는 전각 숫자 같은 다른 글자의 숫자도 받는다.
_TIME_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_VERSION_MAX_LENGTH = 32

_DOCUMENT_KEYS = frozenset({"app", "format", "version", "exported_at", "items"})
_ITEM_KEYS = frozenset(
    {
        "product_no",
        "name",
        "image_url",
        "status",
        "tracking",
        "quantity",
        "created_at",
        "last_fetched_at",
        "last_attempt_at",
        "consecutive_failures",
        "prices",
        "purchases",
    }
)
_PRICE_KEYS = frozenset({"fetched_at", "price", "sold_out"})
_PURCHASE_KEYS = frozenset({"amount", "date"})


@dataclass(frozen=True)
class BackupSummary:
    """백업 파일에 들어 있는 것의 수."""

    exported_at: datetime
    items: int
    prices: int
    purchases: int


@dataclass(frozen=True)
class _ParsedItem:
    product_no: int
    name: str
    image_url: str | None
    status: ItemStatus
    tracking: bool
    quantity: int
    created_at: datetime
    last_fetched_at: datetime | None
    last_attempt_at: datetime | None
    consecutive_failures: int
    # (수집 시각, 판매가, 품절 여부). 오래된 것이 앞에 온다.
    prices: tuple[tuple[datetime, int, bool], ...]
    # (낸 돈, 낸 날). 파일에 적힌 순서다.
    purchases: tuple[tuple[int, date], ...]


@dataclass(frozen=True)
class _ParsedBackup:
    exported_at: datetime
    items: tuple[_ParsedItem, ...]

    @property
    def summary(self) -> BackupSummary:
        return BackupSummary(
            exported_at=self.exported_at,
            items=len(self.items),
            prices=sum(len(item.prices) for item in self.items),
            purchases=sum(len(item.purchases) for item in self.items),
        )


class Backup:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        now: Callable[[], datetime] = utcnow,
        local_tz: tzinfo | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._now = now
        self._local_tz = local_tz

    def today(self) -> date:
        """PC의 현지 날짜. 백업 파일의 이름과 낸 날의 상한에 쓴다."""
        return local_date(self._now(), self._local_tz)

    def export(self) -> dict:
        """등록한 상품, 가격 기록, 결제 기록. 먼저 등록한 상품이 앞에 온다.

        샵에 보낸 요청 기록과 수집 중지 상태는 넣지 않는다. 그 PC가 보낸 요청을 세는 값이다.
        """
        with self._session_factory() as session:
            items = list(session.scalars(select(Item).order_by(Item.created_at, Item.id)))
            prices: dict[int, list[dict]] = {}
            snapshots = select(PriceSnapshot).order_by(PriceSnapshot.fetched_at, PriceSnapshot.id)
            for snapshot in session.scalars(snapshots):
                prices.setdefault(snapshot.item_id, []).append(
                    {
                        "fetched_at": _format_time(snapshot.fetched_at),
                        "price": snapshot.price,
                        "sold_out": snapshot.sold_out,
                    }
                )
            purchases: dict[int, list[dict]] = {}
            for purchase in session.scalars(
                select(Purchase).order_by(Purchase.paid_on, Purchase.id)
            ):
                purchases.setdefault(purchase.item_id, []).append(
                    {"amount": purchase.amount, "date": purchase.paid_on.isoformat()}
                )
        return {
            "app": APP_NAME,
            "format": BACKUP_FORMAT,
            "version": __version__,
            "exported_at": _format_time(self._now()),
            "items": [
                {
                    "product_no": item.product_no,
                    "name": item.name,
                    "image_url": item.image_url,
                    "status": item.status.value,
                    "tracking": item.tracking,
                    "quantity": item.quantity,
                    "created_at": _format_time(item.created_at),
                    "last_fetched_at": _format_time(item.last_fetch_success_at),
                    "last_attempt_at": _format_time(item.last_fetch_attempt_at),
                    "consecutive_failures": item.consecutive_failures,
                    "prices": prices.get(item.id, []),
                    "purchases": purchases.get(item.id, []),
                }
                for item in items
            ],
        }

    def check(self, document: object) -> BackupSummary:
        """아무것도 바꾸지 않고 파일을 검증해 들어 있는 것의 수를 돌려준다."""
        return _parse(document, today=self.today()).summary

    def restore(self, document: object) -> BackupSummary:
        """지금 있는 상품, 가격 기록, 결제 기록을 모두 지우고 파일의 내용으로 바꾼다.

        검증을 모두 마친 뒤에 한 번의 트랜잭션으로 바꾼다. 되거나 전혀 안 되거나다.
        샵에 보낸 요청 기록과 수집 중지 상태는 건드리지 않는다.
        """
        parsed = _parse(document, today=self.today())
        created_at = self._now()
        with self._session_factory() as session:
            # 딸린 기록은 DB가 함께 지우지만(ON DELETE CASCADE), 그 설정에 기대지 않고 먼저 지운다.
            session.execute(delete(Purchase))
            session.execute(delete(PriceSnapshot))
            session.execute(delete(Item))
            for entry in parsed.items:
                item = Item(
                    product_no=entry.product_no,
                    name=entry.name,
                    image_url=entry.image_url,
                    status=entry.status,
                    tracking=entry.tracking,
                    quantity=entry.quantity,
                    last_fetch_success_at=entry.last_fetched_at,
                    last_fetch_attempt_at=entry.last_attempt_at,
                    consecutive_failures=entry.consecutive_failures,
                    created_at=entry.created_at,
                )
                session.add(item)
                session.flush()
                # 가격 기록은 id가 큰 것을 나중 기록으로 읽으므로 오래된 것부터 넣는다.
                if entry.prices:
                    session.execute(
                        insert(PriceSnapshot),
                        [
                            {
                                "item_id": item.id,
                                "fetched_at": fetched_at,
                                "price": price,
                                "sold_out": sold_out,
                            }
                            for fetched_at, price, sold_out in entry.prices
                        ],
                    )
                if entry.purchases:
                    session.execute(
                        insert(Purchase),
                        [
                            {
                                "item_id": item.id,
                                "amount": amount,
                                "paid_on": paid_on,
                                "created_at": created_at,
                            }
                            for amount, paid_on in entry.purchases
                        ],
                    )
            session.commit()
        return parsed.summary


def _format_time(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).strftime(_TIME_FORMAT)


# --- 검증 ---


def _parse(document: object, *, today: date) -> _ParsedBackup:
    if not isinstance(document, dict):
        raise InvalidBackup("문서가 객체가 아님")
    if document.get("app") != APP_NAME:
        raise InvalidBackup("다른 프로그램의 파일")
    file_format = document.get("format")
    if not _is_int(file_format) or file_format < 1:
        raise InvalidBackup("형식 번호")
    # 더 새 형식은 모르는 속성이 있을 수 있으므로 속성을 따지기 전에 가른다.
    if file_format > BACKUP_FORMAT:
        raise BackupTooNew(f"형식 {file_format}")
    _require_keys(document, _DOCUMENT_KEYS, "문서")

    version = document["version"]
    if not isinstance(version, str) or len(version) > _VERSION_MAX_LENGTH:
        raise InvalidBackup("버전")
    exported_at = _time(document["exported_at"], "exported_at")

    entries = document["items"]
    if not isinstance(entries, list) or len(entries) > BACKUP_MAX_ITEMS:
        raise InvalidBackup("상품 수")
    items = tuple(_item(entry, today=today) for entry in entries)

    numbers = [item.product_no for item in items]
    if len(set(numbers)) != len(numbers):
        raise InvalidBackup("상품 번호가 겹침")
    if sum(1 for item in items if item.tracking) > MAX_TRACKED_ITEMS:
        raise InvalidBackup("추적 한도")
    return _ParsedBackup(exported_at=exported_at, items=items)


def _item(entry: object, *, today: date) -> _ParsedItem:
    if not isinstance(entry, dict):
        raise InvalidBackup("상품이 객체가 아님")
    _require_keys(entry, _ITEM_KEYS, "상품")

    name = _text(entry["name"], "상품명").strip()
    if not 1 <= len(name) <= NAME_MAX_LENGTH:
        raise InvalidBackup("상품명 길이")

    image_url = entry["image_url"]
    if image_url is not None:
        image_url = _text(image_url, "이미지 주소")

    try:
        status = ItemStatus(entry["status"])
    except (ValueError, TypeError):
        raise InvalidBackup("상태") from None

    prices = entry["prices"]
    if not isinstance(prices, list) or len(prices) > BACKUP_MAX_PRICES_PER_ITEM:
        raise InvalidBackup("가격 기록 수")
    purchases = entry["purchases"]
    if not isinstance(purchases, list) or len(purchases) > PURCHASES_PER_ITEM_MAX:
        raise InvalidBackup("결제 기록 수")

    return _ParsedItem(
        product_no=_int(entry["product_no"], 1, PRODUCT_NO_MAX, "상품 번호"),
        name=name,
        # 기준에 맞지 않는 이미지 주소는 거절하지 않고 이미지 없이 넣는다 (기획서 9.3).
        image_url=safe_image_url(image_url),
        status=status,
        tracking=_bool(entry["tracking"], "추적"),
        quantity=_int(entry["quantity"], QUANTITY_MIN, QUANTITY_MAX, "수량"),
        created_at=_time(entry["created_at"], "created_at"),
        last_fetched_at=_optional_time(entry["last_fetched_at"], "last_fetched_at"),
        last_attempt_at=_optional_time(entry["last_attempt_at"], "last_attempt_at"),
        consecutive_failures=_int(
            entry["consecutive_failures"], 0, CONSECUTIVE_FAILURES_MAX, "연속 실패"
        ),
        # 같은 시각의 기록은 파일에 적힌 순서를 지킨다(정렬이 순서를 바꾸지 않는다).
        prices=tuple(sorted((_price(price) for price in prices), key=lambda price: price[0])),
        purchases=tuple(_purchase(purchase, today=today) for purchase in purchases),
    )


def _price(entry: object) -> tuple[datetime, int, bool]:
    if not isinstance(entry, dict):
        raise InvalidBackup("가격 기록이 객체가 아님")
    _require_keys(entry, _PRICE_KEYS, "가격 기록")
    return (
        _time(entry["fetched_at"], "fetched_at"),
        _int(entry["price"], PRICE_MIN, PRICE_MAX, "판매가"),
        _bool(entry["sold_out"], "품절 여부"),
    )


def _purchase(entry: object, *, today: date) -> tuple[int, date]:
    if not isinstance(entry, dict):
        raise InvalidBackup("결제 기록이 객체가 아님")
    _require_keys(entry, _PURCHASE_KEYS, "결제 기록")
    value = entry["date"]
    if not isinstance(value, str) or _DATE_PATTERN.fullmatch(value) is None:
        raise InvalidBackup("낸 날 형식")
    try:
        paid_on = date.fromisoformat(value)
    except ValueError:
        raise InvalidBackup("낸 날") from None
    # 시간대가 앞선 PC에서 오늘 적은 결제는 이 PC의 내일일 수 있다. 하루의 여유를 둔다.
    if not PURCHASE_DATE_MIN <= paid_on <= today + timedelta(days=1):
        raise InvalidBackup("낸 날 범위")
    return _int(entry["amount"], 0, PURCHASE_PRICE_MAX, "낸 돈"), paid_on


def _require_keys(entry: dict, keys: frozenset[str], what: str) -> None:
    """정해진 속성이 모두 있고 그 밖의 속성은 없어야 한다."""
    if set(entry) != keys:
        raise InvalidBackup(f"{what}의 속성")


def _is_int(value: object) -> bool:
    # 불리언은 정수의 한 갈래라 따로 거른다.
    return isinstance(value, int) and not isinstance(value, bool)


def _int(value: object, low: int, high: int, what: str) -> int:
    if not _is_int(value) or not low <= value <= high:
        raise InvalidBackup(what)
    return value


def _text(value: object, what: str) -> str:
    """저장할 수 있는 글자여야 한다.

    짝 없는 대리 문자는 JSON에는 적을 수 있어도 DB에 넣지 못한다.
    """
    if not isinstance(value, str):
        raise InvalidBackup(what)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidBackup(f"{what}의 글자") from None
    return value


def _bool(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidBackup(what)
    return value


def _time(value: object, what: str) -> datetime:
    if not isinstance(value, str) or _TIME_PATTERN.fullmatch(value) is None:
        raise InvalidBackup(f"{what} 형식")
    try:
        return datetime.strptime(value, _TIME_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        raise InvalidBackup(what) from None


def _optional_time(value: object, what: str) -> datetime | None:
    if value is None:
        return None
    return _time(value, what)
