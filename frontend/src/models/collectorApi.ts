import { requestJson } from './apiClient';
import { ApiError } from './apiError';
import { isBoolean, isNumber, isRecord } from './guards';
import type { CollectorStatus } from './types';

function parseCollectorStatus(body: unknown): CollectorStatus {
  if (
    isRecord(body) &&
    isNumber(body.requests_today) &&
    isNumber(body.daily_limit) &&
    isBoolean(body.paused_today) &&
    isBoolean(body.halted)
  ) {
    return {
      requests_today: body.requests_today,
      daily_limit: body.daily_limit,
      paused_today: body.paused_today,
      halted: body.halted,
    };
  }
  throw ApiError.client('bad_response');
}

/** GET /api/collector */
export async function fetchCollectorStatus(): Promise<CollectorStatus> {
  return parseCollectorStatus(await requestJson('GET', '/api/collector'));
}

/**
 * POST /api/collector/resume — 3일 연속 거절로 걸린 수집 중지를 푼다. 본문은 없다.
 * 풀린 뒤의 수집 현황을 돌려준다. 중지 상태가 아니어도 그대로 성공한다.
 */
export async function resumeCollector(): Promise<CollectorStatus> {
  return parseCollectorStatus(await requestJson('POST', '/api/collector/resume'));
}
