import { isRecord, requestJson } from './apiClient';
import { ApiError } from './apiError';
import type { Stats, StatusTotal } from './types';

const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

function parseTotal(value: unknown): StatusTotal {
  if (isRecord(value) && isNumber(value.count) && isNumber(value.amount)) {
    return { count: value.count, amount: value.amount };
  }
  throw ApiError.client('bad_response');
}

/** GET /api/stats — 서버가 저장된 값만 더한다. 샵에는 요청이 나가지 않는다. */
export async function fetchStats(): Promise<Stats> {
  const body = await requestJson('GET', '/api/stats');
  if (isRecord(body) && isRecord(body.wanted) && isRecord(body.owned) && isRecord(body.collection)) {
    const { wanted, owned, collection } = body;
    if (
      isNumber(wanted.amount) &&
      isNumber(owned.count) &&
      isNumber(collection.tracked_count) &&
      isNumber(collection.tracked_limit) &&
      isNumber(collection.requests_today) &&
      isNumber(collection.daily_limit) &&
      typeof collection.paused_today === 'boolean' &&
      (collection.last_fetched_at === null || typeof collection.last_fetched_at === 'string')
    ) {
      return {
        wanted: {
          amount: wanted.amount,
          wishlist: parseTotal(wanted.wishlist),
          reserved: parseTotal(wanted.reserved),
        },
        owned: { count: owned.count },
        collection: {
          tracked_count: collection.tracked_count,
          tracked_limit: collection.tracked_limit,
          requests_today: collection.requests_today,
          daily_limit: collection.daily_limit,
          paused_today: collection.paused_today,
          last_fetched_at: collection.last_fetched_at,
        },
      };
    }
  }
  throw ApiError.client('bad_response');
}
