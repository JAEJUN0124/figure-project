"""실행 진입점: `python -m figurevault`

서버를 127.0.0.1의 고정 포트에 띄우고 브라우저를 연다. 포트가 이미 쓰이고 있으면
다른 포트로 옮기지 않는다 (기획서 9.2).

Windows용 실행 파일은 `--tray`를 붙여 부른다. 실행 창 없이 뜨고 알림 영역에 아이콘을 둔다
(기획서 F-07).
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
from figurevault.desktop.autostart import BACKGROUND_FLAG, create_autostart
from figurevault.desktop.dialogs import show_error
from figurevault.desktop.logfile import log_to_file
from figurevault.desktop.tray import create_tray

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
    # 기록 파일에 쓰는 처리기는 따로 센다. 실행 창에 찍는 처리기가 이미 있을 때만 건너뛴다.
    if any(type(existing) is logging.StreamHandler for existing in logger.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def has_console() -> bool:
    """글자를 찍을 실행 창이 있는지. 실행 창 없이 묶은 실행 파일에는 없다."""
    return sys.stdout is not None and sys.stderr is not None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="figurevault", description=f"{APP_NAME} {__version__}")
    parser.add_argument("--no-browser", action="store_true", help="브라우저를 열지 않는다")
    parser.add_argument(
        BACKGROUND_FLAG,
        action="store_true",
        help="로그인할 때 자동으로 실행된 것. 브라우저를 열지 않는다",
    )
    parser.add_argument(
        "--tray", action="store_true", help="알림 영역에 아이콘을 둔다 (Windows용 실행 파일)"
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    url = f"{settings.base_url}/"
    open_browser = not (args.no_browser or args.background)
    # 실행 파일(`--tray`)은 실행 창이 없다. 다른 프로그램이 출력을 받아 가며 띄우면 출력이
    # 있는 것처럼 보이지만, 사용자가 볼 창은 여전히 없으므로 똑같이 다룬다.
    windowed = args.tray or not has_console()
    if windowed:
        # 기록을 볼 곳이 없으므로 파일에 남긴다. 시작하지 못한 이유도 남도록 포트를 확인하기
        # 전에 연결한다. 기록을 남기지 못한다고 시작을 그만두지는 않는다.
        try:
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            log_to_file(settings.log_path)
        except OSError:
            pass

    state = probe_port(settings)
    if state == PORT_OURS:
        print(f"{APP_NAME}가 이미 실행 중입니다: {url}")
        if open_browser:
            webbrowser.open(url)
        return 0
    if state == PORT_OTHER:
        message = (
            f"포트 {settings.port}을 다른 프로그램이 쓰고 있어 {APP_NAME}를 시작할 수 없습니다.\n"
            "그 프로그램을 끈 뒤 다시 실행해 주세요."
        )
        print(message, file=sys.stderr)
        if windowed:
            logging.getLogger("figurevault").error(message.replace("\n", " "))
            show_error(message)
        return 1

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if not windowed:
        show_tool_log()

    app = create_app(settings, auto_collect=True, autostart=create_autostart())
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            log_level="info",
            server_header=False,
            # 실행 창이 없으면 서버의 기본 기록 설정이 없는 출력에 쓰려다 멈춘다.
            log_config=None if windowed else uvicorn.config.LOGGING_CONFIG,
            access_log=not windowed,
        )
    )

    def stop_server() -> None:
        # 서버가 하던 요청을 마치고 스스로 내려가게 한다. 아이콘 스레드에서 불린다.
        server.should_exit = True

    tray = None
    if args.tray:
        tray = create_tray(on_open=lambda: webbrowser.open(url), on_quit=stop_server)
    if tray is not None:
        tray.start()
        # 알림을 누르면 가격 변동이 있는 통계 화면을 연다. 아이콘이 아직 올라가지 못했어도
        # 끼워 둔다. 아이콘은 나중에 올라올 수 있고, 없는 동안의 알림은 조용히 버려진다.
        app.state.notifier = lambda title, body: tray.notify(
            title, body, on_click=lambda: webbrowser.open(f"{url}stats")
        )

    print(f"{APP_NAME} {__version__}: {url}")
    print(f"데이터 폴더: {settings.data_dir}")
    if windowed:
        # 기록 파일의 첫 줄. 언제 어느 버전이 떴는지 남긴다.
        shown = "있음" if tray is not None and tray.shown else "없음"
        logging.getLogger("figurevault").info(
            "%s %s 시작 (알림 영역 아이콘 %s)", APP_NAME, __version__, shown
        )
    if open_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    try:
        server.run()
    finally:
        if tray is not None:
            tray.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
