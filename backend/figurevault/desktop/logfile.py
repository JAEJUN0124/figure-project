"""도구의 기록을 파일에 남긴다 (기획서 F-07).

실행 창 없이 뜬 실행 파일은 기록을 보여 줄 곳이 없다. 수집 결과, 요청을 거절한 이유, 오류의
자세한 내용을 데이터 폴더의 파일에 남긴다. 파일은 정해 둔 크기에서 한 번 돌려 쓴다.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from figurevault.config import LOG_FILE_MAX_BYTES

# 도구의 기록과 서버(uvicorn)의 기록. 서버의 요청 기록(access)은 남기지 않는다.
_LOGGERS = ("figurevault", "uvicorn")


def log_to_file(path: Path) -> None:
    """두 번 불러도 처리기가 겹치지 않고, 쓰지 않을 파일을 열어 두지도 않는다."""
    waiting = [
        logger
        for logger in map(logging.getLogger, _LOGGERS)
        if not any(isinstance(existing, RotatingFileHandler) for existing in logger.handlers)
    ]
    if not waiting:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path, maxBytes=LOG_FILE_MAX_BYTES, backupCount=1, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    for logger in waiting:
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
