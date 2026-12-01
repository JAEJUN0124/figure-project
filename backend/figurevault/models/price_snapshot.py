"""수집 시점별 판매가. 추가만 하고 고치거나 지우지 않는다."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from figurevault.db import Base, UTCDateTime


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"
    __table_args__ = (Index("ix_price_snapshots_item_fetched", "item_id", "fetched_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("items.id", ondelete="CASCADE"), nullable=False
    )
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    sold_out: Mapped[bool] = mapped_column(Boolean, nullable=False)
