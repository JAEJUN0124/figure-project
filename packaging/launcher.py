"""실행 파일의 진입점 (기획서 6.2, F-07).

`python -m figurevault --tray`와 같은 일을 한다. Windows용 실행 파일은 실행 창 없이 뜨므로,
시작하지 못했을 때 이유를 기록 파일에 남기고 창으로 알린다. 실행 창이 있는 경우(개발 중에
창이 있게 묶었을 때)에는 창이 바로 닫히지 않게 붙잡아 둔다.
"""

from __future__ import annotations

import sys
import traceback


def _has_console() -> bool:
    return sys.stdout is not None and sys.stderr is not None


def _keep_output_safe() -> None:
    """출력을 파일이나 다른 프로그램으로 돌렸을 때 한글 때문에 죽지 않게 한다.

    실행 창에 바로 찍을 때는 문제가 없다. 돌린 출력은 PC의 기본 인코딩을 쓰는데,
    한글을 담지 못하는 인코딩이면 출력하다가 오류가 난다. 못 쓰는 글자는 ?로 바꾼다.
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def _wait_before_closing() -> None:
    """실행 창이 닫히기 전에 메시지를 읽을 시간을 준다."""
    if sys.stdin is None or not sys.stdin.isatty():
        return
    try:
        input("Enter 키를 누르면 창이 닫힙니다.")
    except (EOFError, KeyboardInterrupt):
        pass


def _report_failure(windowed: bool) -> None:
    """시작하지 못한 이유를 남긴다. 자세한 내용은 실행 창이나 기록 파일에만 둔다."""
    detail = traceback.format_exc()
    if _has_console():
        print(detail, file=sys.stderr)
        print("FigureVault를 시작하지 못했습니다.", file=sys.stderr)
    if not windowed:
        return
    where = ""
    try:
        from figurevault.config import load_settings

        log_path = load_settings().log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as log:
            log.write(detail)
        where = f"\n자세한 내용: {log_path}"
    except Exception:
        # 기록을 남기지 못해도 창으로는 알린다.
        pass
    try:
        from figurevault.desktop.dialogs import show_error

        show_error(f"FigureVault를 시작하지 못했습니다.{where}")
    except Exception:
        # 알릴 수단이 없다.
        pass


def run() -> int:
    _keep_output_safe()
    # Windows용 실행 파일은 실행 창 없이 뜬다. 출력을 물려받아 떴더라도 사용자가 볼 창은 없다.
    windowed = sys.platform == "win32" or not _has_console()
    try:
        from figurevault.__main__ import main

        arguments = sys.argv[1:]
        if sys.platform == "win32":
            # 알림 영역에 아이콘을 둔다. 창을 닫아도 꺼지지 않고, 아이콘의 메뉴로 끈다.
            arguments = ["--tray", *arguments]
        code = main(arguments)
    except KeyboardInterrupt:
        return 0
    except SystemExit as stop:
        # 인자가 틀렸을 때 등. 실행 창이 없으면 볼 수 없으므로 그대로 끝낸다.
        return stop.code if isinstance(stop.code, int) else 1
    except Exception:
        _report_failure(windowed)
        code = 1
    if code != 0 and not windowed:
        _wait_before_closing()
    return code


if __name__ == "__main__":
    sys.exit(run())
