"""실행 진입점: `python -m figurevault`

서버를 127.0.0.1의 고정 포트에 띄우고 브라우저를 연다. 포트가 이미 쓰이고 있으면
다른 포트로 옮기지 않는다 (기획서 9.2).
"""

from __future__ import annotations

import argparse
import json
import logging
import socket
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

from figurevault import APP_NAME, __version__
from figurevault.app import create_app
from figurevault.config import Settings, load_settings

PORT_FREE = "free"
PORT_OURS = "ours"
PORT_OTHER = "other"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe_port(settings: Settings) -> str:
    """포트가 비었는지, FigureVault가 쓰는지, 다른 프로그램이 쓰는지 확인한다."""
    try:
        with socket.create_connection((settings.host, settings.port), timeout=0.5):
            pass
    except OSError:
        return PORT_FREE

    # 프록시 설정을 거치지 않고 이 PC의 포트에 직접 묻는다. 그 포트의 프로그램이
    # 다른 주소로 넘기더라도 따라가지 않는다.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(f"{settings.base_url}/api/health", timeout=2) as response:
            body = json.loads(response.read(4096))
    except (OSError, ValueError):
        return PORT_OTHER
    if isinstance(body, dict) and body.get("app") == APP_NAME:
        return PORT_OURS
    return PORT_OTHER


def show_tool_log() -> None:
    """도구가 남기는 기록(수집 결과, 요청을 거절한 이유)을 실행 창에 보이게 한다.

    서버(uvicorn)는 자기 기록만 설정하므로 따로 연결하지 않으면 이 기록은 어디에도 나오지 않는다.
    """
    logger = logging.getLogger("figurevault")
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="figurevault", description=f"{APP_NAME} {__version__}")
    parser.add_argument("--no-browser", action="store_true", help="브라우저를 열지 않는다")
    args = parser.parse_args(argv)

    settings = load_settings()
    url = f"{settings.base_url}/"

    state = probe_port(settings)
    if state == PORT_OURS:
        print(f"{APP_NAME}가 이미 실행 중입니다: {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return 0
    if state == PORT_OTHER:
        print(
            f"포트 {settings.port}을 다른 프로그램이 쓰고 있어 {APP_NAME}를 시작할 수 없습니다.\n"
            "그 프로그램을 끈 뒤 다시 실행해 주세요.",
            file=sys.stderr,
        )
        return 1

    show_tool_log()
    app = create_app(settings, auto_collect=True)
    print(f"{APP_NAME} {__version__}: {url}")
    print(f"데이터 폴더: {settings.data_dir}")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
        server_header=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
