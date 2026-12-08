"""실행 파일의 진입점 (기획서 6.2).

`python -m figurevault`와 같은 일을 한다. 실행 파일은 더블클릭으로 띄우므로,
시작하지 못했을 때 실행 창이 바로 닫혀 이유를 못 보는 일이 없게 여기서 붙잡아 둔다.
"""

from __future__ import annotations

import sys
import traceback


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


def run() -> int:
    _keep_output_safe()
    try:
        from figurevault.__main__ import main

        code = main()
    except KeyboardInterrupt:
        return 0
    except Exception:
        # 자세한 내용은 실행 창에만 남긴다.
        traceback.print_exc()
        print("FigureVault를 시작하지 못했습니다.", file=sys.stderr)
        code = 1
    if code != 0:
        _wait_before_closing()
    return code


if __name__ == "__main__":
    sys.exit(run())
