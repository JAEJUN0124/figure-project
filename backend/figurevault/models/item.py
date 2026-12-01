"""등록한 상품."""

from __future__ import annotations

import enum
from datetime import date, datetime

from sqlalchemy import Boolean, Date, Integer, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from figurevault.config import IMAGE_URL_MAX_LENGTH, NAME_MAX_LENGTH
from figurevault.db import Base, UTCDateTime


class ItemStatus(enum.StrEnum):
    WISHLIST = "wishlist"
    RESERVED = "reserved"
    OWNED = "owned"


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
    # 구매 기록은 단계 3에서 쓴다.
    purchase_price: Mapped[int | None] = mapped_column(Integer)
    purchase_date: Mapped[date | None] = mapped_column(Date)
    last_fetch_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
