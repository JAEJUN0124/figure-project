# -*- mode: python ; coding: utf-8 -*-
"""FigureVault 실행 파일 묶기 설정 (기획서 6.2).

서버, 화면, DB 마이그레이션을 실행 파일 하나로 묶는다. 저장소 폴더에서 실행한다.

    cd frontend && npm ci && npm run build
    cd .. && pyinstaller packaging/figurevault.spec --noconfirm

결과는 dist/FigureVault(.exe)에 놓인다. 묶은 뒤 packaging/smoke_test.py로 실행을 확인한다.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
BACKEND = ROOT / "backend"
PACKAGE = BACKEND / "figurevault"
STATIC = PACKAGE / "static"
ICON = PACKAGE / "desktop" / "figurevault.ico"
MIGRATIONS = PACKAGE / "migrations"

if not (STATIC / "index.html").is_file():
    raise SystemExit("화면 파일이 없습니다. frontend 폴더에서 npm run build를 먼저 실행해 주세요.")


def _files(folder: Path, patterns: tuple[str, ...], target: str) -> list[tuple[str, str]]:
    """폴더 바로 아래에서 패턴에 맞는 파일만 고른다. 캐시 폴더는 넣지 않는다."""
    return [(str(path), target) for pattern in patterns for path in sorted(folder.glob(pattern))]


# 화면 파일은 서버가 파일로 읽고, 마이그레이션은 Alembic이 경로로 읽는다.
# 둘 다 코드 묶음이 아니라 파일로 들어가야 하며, 패키지 안의 원래 자리에 놓는다.
datas = [(str(path), str(Path("figurevault/static") / path.relative_to(STATIC).parent))
         for path in sorted(STATIC.rglob("*")) if path.is_file()]
datas += _files(MIGRATIONS, ("*.py", "*.mako"), "figurevault/migrations")
datas += _files(MIGRATIONS / "versions", ("*.py",), "figurevault/migrations/versions")
# 알림 영역 아이콘은 실행 중에 파일로 읽는다.
datas += [(str(ICON), "figurevault/desktop")]

# 이름을 문자열로 불러오는 모듈은 분석에 잡히지 않으므로 직접 적는다.
hiddenimports = [
    # uvicorn은 설정 값의 이름으로 이벤트 루프, 프로토콜, 로그 형식을 불러온다.
    *collect_submodules("uvicorn"),
    # anyio는 쓰는 비동기 백엔드를 이름으로 불러온다.
    "anyio._backends._asyncio",
    # SQLAlchemy는 DB 주소의 이름으로 방언을 불러온다.
    "sqlalchemy.dialects.sqlite",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(BACKEND)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # 개발 도구와 쓰지 않는 표준 모듈은 넣지 않는다.
    excludes=["pytest", "ruff", "pip_audit", "pip", "setuptools", "tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="FigureVault",
    # 실행 창 없이 뜬다. 알림 영역의 아이콘으로 화면을 열고 끈다 (기획서 F-07).
    # 기록은 데이터 폴더의 figurevault.log에 남는다.
    console=False,
    icon=str(ICON),
    # 압축 도구(UPX)로 줄인 실행 파일은 백신이 의심 파일로 보는 일이 잦아 쓰지 않는다.
    upx=False,
    strip=False,
    debug=False,
    bootloader_ignore_signals=False,
    disable_windowed_traceback=False,
    runtime_tmpdir=None,
)
