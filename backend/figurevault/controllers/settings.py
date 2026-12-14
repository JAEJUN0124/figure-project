"""설정 API (docs/api.md 5장). Windows용 실행 파일로 띄웠을 때만 쓸 수 있는 설정이다."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, StrictBool, model_validator

from figurevault.errors import NotAvailable
from figurevault.views.backup_view import SettingsView

router = APIRouter(prefix="/settings")


class SettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    autostart: StrictBool | None = None
    notify: StrictBool | None = None

    @model_validator(mode="after")
    def _require_values(self) -> SettingsRequest:
        if not self.model_fields_set:
            raise ValueError("바꿀 값이 없음")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError("null은 받지 않음")
        return self


def _view(request: Request) -> SettingsView:
    state = request.app.state
    return SettingsView(
        autostart=None if state.autostart is None else state.autostart.enabled(),
        # 알림은 트레이 아이콘이 띄운다. 아이콘이 없으면 쓸 수 없다.
        notify=None if state.notifier is None else state.preferences.notify_enabled(),
    )


@router.get("")
async def get_settings(request: Request) -> SettingsView:
    return _view(request)


@router.patch("")
async def update_settings(body: SettingsRequest, request: Request) -> SettingsView:
    state = request.app.state
    # 쓸 수 없는 설정이 하나라도 섞여 있으면 아무것도 바꾸지 않는다.
    if body.autostart is not None and state.autostart is None:
        raise NotAvailable("자동 실행")
    if body.notify is not None and state.notifier is None:
        raise NotAvailable("알림")
    if body.autostart is not None:
        try:
            state.autostart.set(body.autostart)
        except OSError as error:
            # 정책이나 다른 프로그램이 시작 프로그램 등록을 막은 경우.
            raise NotAvailable(f"자동 실행 등록 실패: {type(error).__name__}") from None
    if body.notify is not None:
        state.preferences.set_notify(body.notify)
    return _view(request)
