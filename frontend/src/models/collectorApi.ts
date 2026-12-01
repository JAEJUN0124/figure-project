import { isRecord, requestJson } from './apiClient';
import { ApiError } from './apiError';
import type { CollectorStatus } from './types';

/** GET /api/collector */
export async function fetchCollectorStatus(): Promise<CollectorStatus> {
  const body = await requestJson('GET', '/api/collector');
  if (
    isRecord(body) &&
    typeof body.requests_today === 'number' &&
    typeof body.daily_limit === 'number' &&
    typeof body.paused_today === 'boolean'
  ) {
    return {
      requests_today: body.requests_today,
      daily_limit: body.daily_limit,
      paused_today: body.paused_today,
    };
  }
  throw ApiError.client('bad_response');
}
