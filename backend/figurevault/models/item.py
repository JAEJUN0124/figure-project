"""등록한 상품."""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import Boolean, Integer, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from figurevault.config import IMAGE_URL_MAX_LENGTH, NAME_MAX_LENGTH
from figurevault.db import Base, UTCDateTime


class ItemStatus(enum.StrEnum):
    WISHLIST = "wishlist"
    RESERVED = "reserved"
    OWNED = "owned"


class DataStatus(enum.StrEnum):
    """가격 기록의 상태 (기획서 4장). 품절은 가격 기록의 값으로 따로 알린다."""

    OK = "ok"
    STALE = "stale"
    FAILED = "failed"
    HALTED = "halted"
    UNTRACKED = "untracked"


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 샵의 상품 번호. 같은 상품은 한 번만 등록된다.
    product_no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH), nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(IMAGE_URL_MAX_LENGTH))
    status: Mapped[ItemStatus] = mapped_column(
        SAEnum(
            ItemStatus,
            native_enum=False,
            length=16,
            values_callable=lambda statuses: [status.value for status in statuses],
        ),
        nullable=False,
        default=ItemStatus.WISHLIST,
    )
    tracking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # 수량. 살 것의 합계는 가격에 수량을 곱하고, 보유 수량은 수량을 더한다.
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    last_fetch_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # 성공이든 실패든 마지막으로 수집을 시도한 시각. 하루에 한 번만 시도하는 데 쓴다.
    last_fetch_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
