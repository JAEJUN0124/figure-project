import { postJsonFile } from './apiClient';
import { ApiError } from './apiError';
import { isNumber, isRecord, isString } from './guards';
import type { BackupSummary } from './types';

/**
 * GET /api/backup — 백업 파일을 내려받는 주소. 응답에 파일 이름이 붙어 와서 브라우저가 파일로 저장한다.
 * 화면은 이 주소로 가는 내려받기 링크를 둔다.
 */
export const BACKUP_DOWNLOAD_PATH = '/api/backup';

function parseBackupSummary(body: unknown): BackupSummary {
  if (
    isRecord(body) &&
    isString(body.exported_at) &&
    isNumber(body.items) &&
    isNumber(body.prices) &&
    isNumber(body.purchases)
  ) {
    return {
      exported_at: body.exported_at,
      items: body.items,
      prices: body.prices,
      purchases: body.purchases,
    };
  }
  throw ApiError.client('bad_response');
}

/**
 * POST /api/backup/check — 백업 파일을 검증하고 들어 있는 것의 수를 돌려준다. 아무것도 바꾸지 않는다.
 * `content`는 고른 파일의 내용 그대로다.
 */
export async function checkBackup(content: ArrayBuffer): Promise<BackupSummary> {
  return parseBackupSummary(await postJsonFile('/api/backup/check', content));
}

/**
 * POST /api/backup/restore — 지금 있는 상품, 가격 기록, 결제 기록을 모두 지우고 파일의 내용으로 바꾼다.
 * 되돌릴 수 없다. 넣은 것의 수를 돌려준다.
 */
export async function restoreBackup(content: ArrayBuffer): Promise<BackupSummary> {
  return parseBackupSummary(await postJsonFile('/api/backup/restore', content));
}
