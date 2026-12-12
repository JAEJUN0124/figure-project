"""PC의 현지 날짜.

하루 요청 상한, 거절 뒤의 중지, 하루 1회 수집, 구매일 검증이 모두 같은 "오늘"을 쓰도록
날짜 계산을 한 곳에 둔다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, tzinfo


def local_date(now: datetime, tz: tzinfo | None) -> date:
    """그 시각의 현지 날짜. `tz`가 None이면 PC의 시간대다."""
    return now.astimezone(tz).date()


def local_day_start(now: datetime, tz: tzinfo | None) -> datetime:
    """그 시각이 속한 현지 날짜의 0시를 UTC로 돌려준다."""
    return _midnight(local_date(now, tz), tz)


def local_day_end(now: datetime, tz: tzinfo | None) -> datetime:
    """다음 현지 날짜의 0시."""
    return _midnight(local_date(now, tz) + timedelta(days=1), tz)


def _midnight(day: date, tz: tzinfo | None) -> datetime:
    # 지금의 UTC 차이를 0시에 그대로 쓰지 않고 그 날짜의 0시를 다시 현지 시각으로 읽는다.
    # 서머타임이 바뀌는 날에도 0시가 맞게 나온다.
    midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
    return midnight.astimezone(UTC)
