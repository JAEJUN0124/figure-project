"""설정 값과 수집 규칙.

수집 규칙(간격, 상한 등)은 기획서 5.2의 값이며 실행 중에 바꿀 수 없도록 상수로 둔다.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import URL

from figurevault import APP_NAME

# 샵
SHOP_HOST = "maniahouse.co.kr"

# 수집 규칙 (기획서 5.2)
# 자동 수집의 요청 간격. 샵 robots.txt의 Crawl-delay 값이다.
MIN_REQUEST_INTERVAL_SECONDS = 10
# 사용자가 직접 누른 요청(검색, 등록)의 간격. 하루 상한은 똑같이 적용된다.
USER_REQUEST_INTERVAL_SECONDS = 1
DAILY_REQUEST_LIMIT = 100
MAX_TRACKED_ITEMS = 50
REFUSAL_STATUS_CODES = frozenset({403, 429, 503})
# 샵의 응답을 받은 날을 기준으로 이만큼 연속 거절되면 사용자가 풀 때까지 수집을 중지한다.
REFUSAL_DAYS_BEFORE_HALT = 3

# 하루 1회 수집 (기획서 F-03, 5.2)
# 이 시각(PC의 현지 시각) 이후에, 그날 수집을 시도하지 않은 추적 상품을 수집한다.
COLLECTION_HOUR = 4
# 수집할 상품이 있는지 확인하는 주기. PC가 잠들었다 깨어나도 1분 안에 알아챈다.
COLLECTION_CHECK_INTERVAL_SECONDS = 60
# 샵에 연결조차 하지 못했을 때(네트워크 끊김 등) 수집을 다시 시도하기까지 쉬는 시간.
UNREACHABLE_RETRY_MINUTES = 60

# 데이터 상태 (기획서 4장)
STALE_AFTER_HOURS = 36
FAILURES_BEFORE_FAILED = 3

# 외부 요청 통제 (기획서 9.1)
REQUEST_TIMEOUT_SECONDS = 15
# 연결하는 데 쓰는 시간. 요청 전체의 제한 시간보다 짧게 두어, 응답 없이 매달린 연결을
# "샵에 닿지 못함"으로 구분할 수 있게 한다.
CONNECT_TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

# 가져온 데이터 처리 (기획서 9.3)
PRICE_MIN = 1
PRICE_MAX = 10_000_000
NAME_MAX_LENGTH = 200
IMAGE_URL_MAX_LENGTH = 500

# 결제 기록 (기획서 F-02). 낸 돈에는 배송비 같은 것이 들어갈 수 있어 판매가보다 넓게 받는다.
PURCHASE_PRICE_MAX = 100_000_000
PURCHASE_DATE_MIN = date(2000, 1, 1)
# 상품 하나에 적을 수 있는 결제 기록의 수. 예약금과 잔금, 여러 번 산 것을 적기에 넉넉한 값이다.
PURCHASES_PER_ITEM_MAX = 50
QUANTITY_MIN = 1
QUANTITY_MAX = 99

# 가격 변동을 견주는 두 번째 기준 시점 (기획서 F-05). 이만큼 전의 값과 비교한다.
RECENT_CHANGE_DAYS = 7

# 백업과 되돌리기 (기획서 F-06). 남이 만든 파일이 들어올 수 있어 크기와 건수를 묶어 둔다.
BACKUP_FORMAT = 1
BACKUP_MAX_BYTES = 20 * 1024 * 1024
BACKUP_MAX_ITEMS = 2000
BACKUP_MAX_PRICES_PER_ITEM = 5000
CONSECUTIVE_FAILURES_MAX = 1_000_000
PRODUCT_NO_MAX = 2**31 - 1

# 도구의 기록 파일 (기획서 F-07). 실행 창 없이 뜬 실행 파일이 쓴다.
LOG_FILE_NAME = "figurevault.log"
LOG_FILE_MAX_BYTES = 256 * 1024

# 이름 검색 (기획서 F-01)
SEARCH_KEYWORD_MAX_LENGTH = 50
# 검색 결과 첫 페이지에서 읽는 상품 수의 상한. 샵은 한 페이지에 21개를 보여 준다.
SEARCH_RESULT_LIMIT = 30

DATA_DIR_ENV = "FIGUREVAULT_DATA_DIR"
DB_FILE_NAME = "figurevault.db"

PACKAGE_DIR = Path(__file__).resolve().parent


def default_data_dir() -> Path:
    """OS의 사용자 데이터 폴더 아래 FigureVault 폴더 (기획서 6.1)."""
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
    def log_path(self) -> Path:
        return self.data_dir / LOG_FILE_NAME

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
