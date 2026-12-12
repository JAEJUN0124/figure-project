"""하루 1회 수집을 돌리는 반복 (기획서 F-03).

정해진 시각에 한 번 깨어나는 대신 짧은 주기로 수집할 상품이 있는지 확인한다.
PC가 잠들었다 깨어나거나 꺼져 있던 날이 있어도, 켜진 뒤 한 주기 안에 수집을 시작한다.
수집할 상품이 없을 때의 확인은 DB를 한 번 읽을 뿐이고 샵에는 요청을 보내지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from figurevault.config import COLLECTION_CHECK_INTERVAL_SECONDS
from figurevault.models.collection import PriceCollection

logger = logging.getLogger("figurevault")


async def run_daily_collection(
    collection: PriceCollection,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    interval: float = COLLECTION_CHECK_INTERVAL_SECONDS,
) -> None:
    """서버가 꺼질 때 취소될 때까지 돈다."""
    while True:
        try:
            run = await collection.collect_due()
        except Exception:
            # 한 번의 오류로 수집이 영영 멈추지 않게 한다. 자세한 내용은 실행 창에만 남긴다.
            logger.exception("수집 작업 중 오류")
        else:
            if run.collected or run.failed:
                logger.info(
                    "수집: 성공 %d건, 실패 %d건%s",
                    run.collected,
                    run.failed,
                    " (샵 거절 또는 하루 상한으로 멈춤)" if run.stopped else "",
                )
        await sleep(interval)
