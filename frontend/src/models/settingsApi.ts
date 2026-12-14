import { requestJson } from './apiClient';
import { ApiError } from './apiError';
import { isBoolean, isNullable, isRecord } from './guards';
import type { Settings, SettingsPatch } from './types';

function parseSettings(body: unknown): Settings {
  if (
    isRecord(body) &&
    isNullable(body.autostart, isBoolean) &&
    isNullable(body.notify, isBoolean)
  ) {
    return { autostart: body.autostart, notify: body.notify };
  }
  throw ApiError.client('bad_response');
}

/** GET /api/settings — 지금 실행 방식에서 쓸 수 없는 설정은 null로 온다. */
export async function fetchSettings(): Promise<Settings> {
  return parseSettings(await requestJson('GET', '/api/settings'));
}

/** PATCH /api/settings — 바꿀 속성만 보낸다. 바뀐 뒤의 설정을 돌려준다. */
export async function updateSettings(patch: SettingsPatch): Promise<Settings> {
  return parseSettings(await requestJson('PATCH', '/api/settings', patch));
}
