"""샵으로 보낸 요청 기록. 하루 요청 상한과 거절 응답을 세는 데 쓴다."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer
from sqlalchemy.orm import Mapped, mapped_column

from figurevault.db import Base, UTCDateTime


class FetchLog(Base):
    __tablename__ = "fetch_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)
    # 응답을 받지 못했으면 비워 둔다 (연결 실패, 제한 시간 초과, 요청 도중 종료).
    status_code: Mapped[int | None] = mapped_column(Integer)
