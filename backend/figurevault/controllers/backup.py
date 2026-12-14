"""백업 API (docs/api.md 6장)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse, Response

from figurevault.config import BACKUP_MAX_BYTES
from figurevault.errors import BackupTooLarge, InvalidBackup
from figurevault.models.backup import Backup
from figurevault.views.backup_view import BackupSummaryView, render_backup_summary
from figurevault.views.error_view import render_error

router = APIRouter(prefix="/backup")

# 브라우저가 붙이는 값. 다른 사이트의 페이지가 시킨 요청이면 "cross-site"다.
_OWN_FETCH_SITES = frozenset({"same-origin", "none"})


def _backup(request: Request) -> Backup:
    return request.app.state.backup


async def _read_document(request: Request) -> object:
    """본문을 정해 둔 크기까지만 읽어 JSON으로 푼다. 넘으면 읽다가 멈춘다."""
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > BACKUP_MAX_BYTES:
        raise BackupTooLarge()
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > BACKUP_MAX_BYTES:
            raise BackupTooLarge()
    try:
        return json.loads(bytes(body))
    except (ValueError, RecursionError):
        # 글자 인코딩이 틀렸거나, JSON이 아니거나, 지나치게 깊이 겹친 문서다.
        raise InvalidBackup("JSON으로 읽지 못함") from None


@router.get("")
async def download_backup(request: Request) -> Response:
    """기록 전체를 파일로 내려받는다. 샵에는 요청을 보내지 않는다."""
    # 구매 기록이 통째로 들어 있다. 다른 사이트는 응답을 읽지 못하지만, 그 사이트의 페이지가
    # 내려받기를 시키는 것도 받지 않는다. 이 값을 보내지 않는 옛 브라우저는 그대로 받는다.
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site not in _OWN_FETCH_SITES:
        return render_error("forbidden")
    backup = _backup(request)
    name = f"figurevault-backup-{backup.today().isoformat()}.json"
    return JSONResponse(
        backup.export(), headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )


@router.post("/check")
async def check_backup(request: Request) -> BackupSummaryView:
    """아무것도 바꾸지 않고 백업 파일을 검증해 들어 있는 것의 수를 돌려준다."""
    return render_backup_summary(_backup(request).check(await _read_document(request)))


@router.post("/restore")
async def restore_backup(request: Request) -> BackupSummaryView:
    """지금 기록을 백업 파일의 내용으로 바꾼다. 되돌릴 수 없다."""
    return render_backup_summary(_backup(request).restore(await _read_document(request)))
