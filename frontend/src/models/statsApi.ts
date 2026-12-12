import { isRecord, requestJson } from './apiClient';
import { ApiError } from './apiError';
import { parseItem } from './itemsApi';
import type { Stats, StatusTotal } from './types';

const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const isBoolean = (v: unknown): v is boolean => typeof v === 'boolean';

function parseTotal(value: unknown): StatusTotal {
  if (isRecord(value) && isNumber(value.count) && isNumber(value.amount)) {
    return { count: value.count, amount: value.amount };
  }
  throw ApiError.client('bad_response');
}

/** GET /api/stats — 서버가 저장된 값만 더한다. 샵에는 요청이 나가지 않는다. */
export async function fetchStats(): Promise<Stats> {
  const body = await requestJson('GET', '/api/stats');
  if (
    isRecord(body) &&
    isRecord(body.wanted) &&
    isRecord(body.owned) &&
    Array.isArray(body.changed_items) &&
    isRecord(body.collection)
  ) {
    const { wanted, owned, collection } = body;
    if (
      isNumber(wanted.amount) &&
      isNumber(wanted.change) &&
      isNumber(owned.count) &&
      isNumber(collection.tracked_count) &&
      isNumber(collection.tracked_limit) &&
      isNumber(collection.requests_today) &&
      isNumber(collection.daily_limit) &&
      isBoolean(collection.paused_today) &&
      isBoolean(collection.halted) &&
      isNumber(collection.stale_count) &&
      isNumber(collection.failed_count) &&
      (collection.last_fetched_at === null || typeof collection.last_fetched_at === 'string')
    ) {
      return {
        wanted: {
          amount: wanted.amount,
          change: wanted.change,
          wishlist: parseTotal(wanted.wishlist),
          reserved: parseTotal(wanted.reserved),
        },
        owned: { count: owned.count },
        changed_items: body.changed_items.map(parseItem),
        collection: {
          tracked_count: collection.tracked_count,
          tracked_limit: collection.tracked_limit,
          requests_today: collection.requests_today,
          daily_limit: collection.daily_limit,
          paused_today: collection.paused_today,
          halted: collection.halted,
          stale_count: collection.stale_count,
          failed_count: collection.failed_count,
          last_fetched_at: collection.last_fetched_at,
        },
      };
    }
  }
  throw ApiError.client('bad_response');
}
