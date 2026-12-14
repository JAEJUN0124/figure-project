import { requestJson } from './apiClient';
import { ApiError } from './apiError';
import { isBoolean, isNullable, isNumber, isRecord, isString } from './guards';
import { parseItem } from './itemsApi';
import type { ReservedTotal, Stats, StatusTotal, YearSpending } from './types';

function parseTotal(value: unknown): StatusTotal {
  if (isRecord(value) && isNumber(value.count) && isNumber(value.amount)) {
    return { count: value.count, amount: value.amount };
  }
  throw ApiError.client('bad_response');
}

/** 예약 상품의 합. 남은 금액과 함께 이미 낸 돈이 온다. */
function parseReservedTotal(value: unknown): ReservedTotal {
  if (isRecord(value) && isNumber(value.paid_amount)) {
    return { ...parseTotal(value), paid_amount: value.paid_amount };
  }
  throw ApiError.client('bad_response');
}

/** 한 해의 지출. 월별 값은 1월부터 12월까지 꼭 12개여야 한다. */
function parseYearSpending(value: unknown): YearSpending {
  if (
    isRecord(value) &&
    isNumber(value.year) &&
    isNumber(value.amount) &&
    isNumber(value.count) &&
    Array.isArray(value.months) &&
    value.months.length === 12 &&
    value.months.every(isNumber)
  ) {
    return {
      year: value.year,
      amount: value.amount,
      count: value.count,
      months: [...value.months],
    };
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
    Array.isArray(body.spending) &&
    isRecord(body.collection)
  ) {
    const { wanted, owned, collection } = body;
    if (
      isNumber(wanted.amount) &&
      isNumber(wanted.change) &&
      isNumber(owned.count) &&
      isNumber(owned.amount) &&
      isNumber(owned.this_year_amount) &&
      isNumber(collection.tracked_count) &&
      isNumber(collection.tracked_limit) &&
      isNumber(collection.requests_today) &&
      isNumber(collection.daily_limit) &&
      isBoolean(collection.paused_today) &&
      isBoolean(collection.halted) &&
      isNumber(collection.stale_count) &&
      isNumber(collection.failed_count) &&
      isNullable(collection.last_fetched_at, isString)
    ) {
      return {
        wanted: {
          amount: wanted.amount,
          change: wanted.change,
          wishlist: parseTotal(wanted.wishlist),
          reserved: parseReservedTotal(wanted.reserved),
        },
        owned: {
          count: owned.count,
          amount: owned.amount,
          this_year_amount: owned.this_year_amount,
        },
        changed_items: body.changed_items.map(parseItem),
        spending: body.spending.map(parseYearSpending),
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
