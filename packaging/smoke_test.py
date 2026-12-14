"""묶은 실행 파일이 실제로 뜨는지 확인한다 (기획서 6.2).

    python packaging/smoke_test.py dist/FigureVault.exe

실행 파일을 임시 데이터 폴더로 띄우고, 서버가 응답하는지, DB가 만들어졌는지, 화면 파일이
들어 있는지를 확인한 뒤 끈다. 브라우저를 열지 않고 샵에는 요청을 보내지 않는다.
Windows의 시작 프로그램 등록은 읽기만 하고 바꾸지 않는다. 표준 라이브러리만 쓴다.

Windows용 실행 파일은 실행 창 없이 뜬다. 알림 영역의 아이콘이 올라갔으면 그 메뉴의 `종료`를
누른 것과 같은 메시지를 보내 꺼지는지도 본다 (기획서 F-07).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HOST = "127.0.0.1"
PORT = 47800
BASE_URL = f"http://{HOST}:{PORT}"
APP_NAME = "FigureVault"
DATA_DIR_ENV = "FIGUREVAULT_DATA_DIR"
FONT_LICENSE_PATH = "/licenses/NotoSansKR-OFL.txt"
LOG_FILE_NAME = "figurevault.log"
# 알림 영역 아이콘의 창 이름과 `종료` 메뉴의 번호. backend/figurevault/desktop/tray.py와 같다.
TRAY_WINDOW_CLASS = "FigureVaultTray"
TRAY_QUIT_COMMAND = 2
WM_COMMAND = 0x0111
QUIT_TIMEOUT_SECONDS = 20
# 파일 하나로 묶은 실행 파일은 처음 뜰 때 임시 폴더에 풀리느라 시간이 걸린다.
STARTUP_TIMEOUT_SECONDS = 90

# 이 PC의 포트에 직접 묻는다. 프록시 설정을 거치지 않는다.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class CheckFailed(Exception):
    pass


def port_in_use() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


def get(path: str) -> tuple[int, dict[str, str], bytes]:
    try:
        with _opener.open(f"{BASE_URL}{path}", timeout=5) as response:
            headers = {name.lower(): value for name, value in response.headers.items()}
            return response.status, headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, {}, error.read()


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailed(message)
    print(f"  확인: {message}")


def wait_until_up(process: subprocess.Popen) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise CheckFailed(f"실행 파일이 뜨지 못하고 끝남 (종료 코드 {process.returncode})")
        try:
            status, _, _ = get("/api/health")
        except OSError:
            status = None
        if status == 200:
            return
        time.sleep(0.5)
    raise CheckFailed(f"{STARTUP_TIMEOUT_SECONDS}초 안에 서버가 응답하지 않음")


def run_checks(data_dir: Path, expected_version: str | None) -> None:
    status, _, body = get("/api/health")
    health = json.loads(body)
    expect(status == 200 and health.get("app") == APP_NAME, "서버가 FigureVault로 응답함")
    if expected_version is not None:
        expect(
            health.get("version") == expected_version,
            f"버전이 {expected_version}임 (응답: {health.get('version')})",
        )

    # 목록을 읽으려면 DB 파일이 만들어지고 마이그레이션이 끝나 있어야 한다.
    status, _, body = get("/api/items")
    expect(status == 200, "상품 목록 API가 응답함 (마이그레이션 파일이 들어 있음)")
    json.loads(body)
    expect(any(data_dir.glob("*.db")), "DB 파일이 지정한 데이터 폴더에 만들어짐")

    status, headers, body = get("/")
    page = body.decode("utf-8")
    expect(status == 200 and 'id="root"' in page, "화면 파일(index.html)이 들어 있음")
    expect("content-security-policy" in headers, "화면 응답에 보안 헤더가 붙음")

    # 화면이 불러오는 스크립트와 스타일이 올바른 형식으로 나오는지 본다.
    # 형식이 틀리면 브라우저가 막아 화면이 빈다.
    scripts = re.findall(r'<script[^>]+src="(/[^"]+\.js)"', page)
    styles = re.findall(r'<link[^>]+href="(/[^"]+\.css)"', page)
    expect(bool(scripts) and bool(styles), "화면이 스크립트와 스타일 파일을 가리킴")
    for path, kind in [(scripts[0], "text/javascript"), (styles[0], "text/css")]:
        status, headers, body = get(path)
        content_type = headers.get("content-type", "")
        expect(
            status == 200 and content_type.startswith(kind) and len(body) > 0,
            f"{path} 가 {kind} 형식으로 나옴",
        )

    # 화면에 쓰는 글꼴(Noto Sans KR)의 라이선스 문서가 실행 파일에 함께 들어 있어야 한다.
    status, _, body = get(FONT_LICENSE_PATH)
    expect(
        status == 200 and b"SIL Open Font License" in body,
        f"글꼴 라이선스 문서({FONT_LICENSE_PATH})가 들어 있음",
    )

    status, _, body = get("/stats")
    expect(status == 200 and b'id="root"' in body, "통계 화면 주소(/stats)가 열림")
    status, _, body = get("/items/1")
    expect(status == 200 and b'id="root"' in body, "상세 화면 주소(/items/<id>)가 열림")

    # 통계는 두 번째 마이그레이션이 만든 열과 표를 읽는다.
    status, _, body = get("/api/stats")
    expect(status == 200 and "spending" in json.loads(body), "통계 API가 응답함")

    # 실행 파일은 하루 1회 수집을 켠 채로 뜬다. 등록한 상품이 없으므로 샵에 요청이 나가면 안 된다.
    status, _, body = get("/api/collector")
    collector = json.loads(body)
    expect(
        status == 200 and collector.get("requests_today") == 0 and collector.get("halted") is False,
        "수집 현황 API가 응답하고 샵에 보낸 요청이 없음",
    )

    # 세 번째 마이그레이션이 만든 결제 기록 표와 수량을 읽는다.
    status, headers, body = get("/api/backup")
    backup = json.loads(body)
    expect(
        status == 200
        and backup.get("app") == APP_NAME
        and backup.get("items") == []
        and "attachment" in headers.get("content-disposition", ""),
        "백업 받기가 빈 백업 파일을 내려 줌",
    )

    # 실행 파일로 떴으므로 자동 실행은 쓸 수 있는 설정이어야 한다(값은 PC마다 다를 수 있다).
    # 알림은 알림 영역 아이콘이 올라갔을 때만 쓸 수 있다.
    status, _, body = get("/api/settings")
    settings = json.loads(body)
    expect(
        status == 200 and isinstance(settings.get("autostart"), bool) and "notify" in settings,
        f"설정 API가 응답하고 자동 실행을 쓸 수 있음 (응답: {settings})",
    )

    if sys.platform == "win32":
        # 실행 창이 없으므로 기록은 데이터 폴더의 파일에 남아야 한다.
        log_file = data_dir / LOG_FILE_NAME
        expect(
            log_file.is_file() and log_file.stat().st_size > 0,
            f"기록 파일({LOG_FILE_NAME})이 데이터 폴더에 남음",
        )


def quit_from_tray(process: subprocess.Popen) -> bool | None:
    """알림 영역 아이콘의 `종료`를 누른 것과 같은 메시지를 보내 꺼지는지 본다.

    아이콘의 창이 없으면(알림 영역이 없는 세션) None을 돌려준다.

    창은 이름으로만 찾는다. 이 스크립트는 포트가 이미 쓰이고 있으면 시작하지 않으므로,
    찾은 창은 방금 띄운 실행 파일의 것이다.
    """
    if sys.platform != "win32":
        return None
    import ctypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    user32.PostMessageW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_size_t,
        ctypes.c_ssize_t,
    ]
    window = user32.FindWindowW(TRAY_WINDOW_CLASS, None)
    if not window:
        return None
    user32.PostMessageW(window, WM_COMMAND, TRAY_QUIT_COMMAND, 0)
    try:
        process.wait(timeout=QUIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return False
    return True


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        # 파일 하나로 묶은 실행 파일은 프로세스가 둘이다. 딸린 프로세스까지 끈다.
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        process.terminate()
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=15)


def main() -> int:
    parser = argparse.ArgumentParser(description="묶은 실행 파일이 뜨는지 확인한다")
    parser.add_argument("executable", type=Path, help="확인할 실행 파일")
    parser.add_argument("--version", help="실행 파일이 알려야 하는 버전 (예: 0.1.0)")
    args = parser.parse_args()

    executable = args.executable.resolve()
    if not executable.is_file():
        print(f"실행 파일이 없습니다: {executable}", file=sys.stderr)
        return 2
    if port_in_use():
        # 이미 떠 있는 FigureVault를 묶은 실행 파일로 잘못 보지 않게 미리 막는다.
        print(f"포트 {PORT}을 이미 쓰고 있어 확인할 수 없습니다.", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        data_dir = Path(temp) / "data"
        env = {**os.environ, DATA_DIR_ENV: str(data_dir)}
        print(f"실행: {executable}")
        process = subprocess.Popen(
            [str(executable), "--no-browser"],
            env=env,
            stdin=subprocess.DEVNULL,
            cwd=temp,
        )
        try:
            wait_until_up(process)
            run_checks(data_dir, args.version)
            quit_worked = quit_from_tray(process)
            if quit_worked is None:
                print("  건너뜀: 알림 영역 아이콘이 없어 `종료`는 확인하지 못함")
            else:
                expect(quit_worked, "알림 영역 아이콘의 `종료`로 프로그램이 꺼짐")
        except CheckFailed as failure:
            print(f"실패: {failure}", file=sys.stderr)
            return 1
        finally:
            stop(process)
            # 끈 뒤에 포트가 풀렸는지 본다. 남아 있으면 프로세스가 남은 것이다.
            time.sleep(1)
            if port_in_use():
                print(f"경고: 끈 뒤에도 포트 {PORT}이 쓰이고 있습니다.", file=sys.stderr)

    print("실행 파일 확인을 마쳤습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
