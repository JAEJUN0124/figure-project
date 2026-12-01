"""설정 값과 수집 규칙.

수집 규칙(간격, 상한 등)은 README 5.2의 값이며 실행 중에 바꿀 수 없도록 상수로 둔다.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import URL

from figurevault import APP_NAME

# 샵
SHOP_HOST = "maniahouse.co.kr"

# 수집 규칙 (README 5.2)
# 자동 수집의 요청 간격. 샵 robots.txt의 Crawl-delay 값이다.
MIN_REQUEST_INTERVAL_SECONDS = 10
# 사용자가 직접 누른 요청(검색, 등록)의 간격. 하루 상한은 똑같이 적용된다.
USER_REQUEST_INTERVAL_SECONDS = 1
DAILY_REQUEST_LIMIT = 100
MAX_TRACKED_ITEMS = 50
REFUSAL_STATUS_CODES = frozenset({403, 429, 503})

# 외부 요청 통제 (README 9.1)
REQUEST_TIMEOUT_SECONDS = 15
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

# 가져온 데이터 처리 (README 9.3)
PRICE_MIN = 1
PRICE_MAX = 10_000_000
NAME_MAX_LENGTH = 200
IMAGE_URL_MAX_LENGTH = 500

# 이름 검색 (README F-01)
SEARCH_KEYWORD_MAX_LENGTH = 50
# 검색 결과 첫 페이지에서 읽는 상품 수의 상한. 샵은 한 페이지에 21개를 보여 준다.
SEARCH_RESULT_LIMIT = 30

DATA_DIR_ENV = "FIGUREVAULT_DATA_DIR"
DB_FILE_NAME = "figurevault.db"

PACKAGE_DIR = Path(__file__).resolve().parent


def default_data_dir() -> Path:
    """OS의 사용자 데이터 폴더 아래 FigureVault 폴더 (README 6.1)."""
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_NAME


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=default_data_dir)
    host: str = "127.0.0.1"
    port: int = 47800
    static_dir: Path = PACKAGE_DIR / "static"

    @property
    def db_path(self) -> Path:
        return self.data_dir / DB_FILE_NAME

    @property
    def db_url(self) -> URL:
        # 문자열로 조립하면 경로의 %가 다른 문자로 풀려 엉뚱한 파일을 열 수 있다.
        return URL.create("sqlite", database=str(self.db_path))

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset({f"http://{host}" for host in self.allowed_hosts})


def load_settings() -> Settings:
    return Settings()
