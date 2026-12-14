"""결제 기록. 상품 하나에 낸 돈을 여러 건 적는다 (기획서 F-02)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from figurevault.db import Base, UTCDateTime


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (Index("ix_purchases_item", "item_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("items.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    # 낸 날. PC의 현지 날짜다.
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
