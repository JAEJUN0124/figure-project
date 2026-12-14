"""하루 1회 수집을 돌리는 반복 (기획서 F-03).

정해진 시각에 한 번 깨어나는 대신 짧은 주기로 수집할 상품이 있는지 확인한다.
PC가 잠들었다 깨어나거나 꺼져 있던 날이 있어도, 켜진 뒤 한 주기 안에 수집을 시작한다.
수집할 상품이 없을 때의 확인은 DB를 한 번 읽을 뿐이고 샵에는 요청을 보내지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from figurevault.config import COLLECTION_CHECK_INTERVAL_SECONDS, UNREACHABLE_RETRY_MINUTES
from figurevault.models.collection import (
    STOPPED_BY_HALT,
    STOPPED_BY_LIMIT,
    STOPPED_BY_REFUSAL,
    STOPPED_UNREACHABLE,
    PriceCollection,
    PriceEvent,
)

logger = logging.getLogger("figurevault")

# 수집이 요청을 보내다가 멈춘 이유를 실행 창에 남기는 문장.
_STOP_NOTES = {
    STOPPED_BY_REFUSAL: "샵이 요청을 거절했습니다. 오늘은 수집을 멈춥니다.",
    STOPPED_BY_LIMIT: "오늘 보낼 수 있는 요청을 모두 썼습니다. 남은 상품은 내일 수집합니다.",
    STOPPED_BY_HALT: (
        "샵이 여러 날 연속 거절해 수집을 중지했습니다. 통계 화면에서 다시 켤 수 있습니다."
    ),
    STOPPED_UNREACHABLE: (
        f"샵에 연결하지 못했습니다. {UNREACHABLE_RETRY_MINUTES}분 뒤에 수집을 다시 시도합니다."
    ),
}


async def run_daily_collection(
    collection: PriceCollection,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    interval: float = COLLECTION_CHECK_INTERVAL_SECONDS,
    announce: Callable[[tuple[PriceEvent, ...]], None] | None = None,
) -> None:
    """서버가 꺼질 때 취소될 때까지 돈다.

    `announce`는 수집에서 가격이 내렸거나 품절이 풀린 살 것이 있을 때 한 번 부른다 (기획서 F-07).
    """
    while True:
        try:
            run = await collection.collect_due()
        except Exception:
            # 한 번의 오류로 수집이 영영 멈추지 않게 한다. 자세한 내용은 실행 창에만 남긴다.
            logger.exception("수집 작업 중 오류")
        else:
            if run.collected or run.failed:
                logger.info("수집: 성공 %d건, 실패 %d건", run.collected, run.failed)
            if run.cause in _STOP_NOTES:
                logger.info(_STOP_NOTES[run.cause])
            if run.events and announce is not None:
                try:
                    announce(run.events)
                except Exception:
                    # 알림을 띄우지 못해도 수집은 이어 간다.
                    logger.exception("알림을 띄우지 못했습니다")
        await sleep(interval)
