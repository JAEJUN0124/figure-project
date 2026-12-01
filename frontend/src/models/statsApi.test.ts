import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { fetchStats } from './statsApi';

const STATS = {
  wanted: {
    amount: 1498900,
    wishlist: { count: 3, amount: 600900 },
    reserved: { count: 2, amount: 898000 },
  },
  owned: { count: 1 },
  collection: {
    tracked_count: 5,
    tracked_limit: 50,
    requests_today: 5,
    daily_limit: 100,
    paused_today: false,
    last_fetched_at: '2026-12-01T03:00:00Z',
  },
};

function stubJson(body: unknown) {
  const mock = vi.fn(
    async (..._args: Parameters<typeof fetch>) =>
      new Response(JSON.stringify(body), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
  );
  vi.stubGlobal('fetch', mock);
  return mock;
}

async function catchError(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof ApiError) {
      return error;
    }
    throw error;
  }
  throw new Error('오류가 나야 한다');
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('fetchStats', () => {
  it('통계를 GET으로 읽어 그대로 돌려준다', async () => {
    const fetchMock = stubJson(STATS);

    const stats = await fetchStats();

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/stats');
    expect(init?.method).toBe('GET');
    expect(stats).toEqual(STATS);
  });

  it('상품이 없어 마지막 수집 시각이 없는 응답도 읽는다', async () => {
    stubJson({ ...STATS, collection: { ...STATS.collection, last_fetched_at: null } });

    expect((await fetchStats()).collection.last_fetched_at).toBeNull();
  });

  it('응답에 없는 값은 버린다', async () => {
    stubJson({ ...STATS, extra: 1, owned: { count: 1, amount: 999 } });

    expect(await fetchStats()).toEqual(STATS);
  });

  it.each([
    ['빈 객체', {}],
    ['살 것이 빠짐', { ...STATS, wanted: undefined }],
    ['합계가 글자', { ...STATS, wanted: { ...STATS.wanted, amount: '1498900' } }],
    ['상태별 값이 빠짐', { ...STATS, wanted: { ...STATS.wanted, reserved: null } }],
    ['보유 수가 빠짐', { ...STATS, owned: {} }],
    ['중지 여부가 숫자', { ...STATS, collection: { ...STATS.collection, paused_today: 0 } }],
    ['수집 시각이 숫자', { ...STATS, collection: { ...STATS.collection, last_fetched_at: 0 } }],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_name, body) => {
    stubJson(body);

    const error = await catchError(fetchStats());

    expect(error.code).toBe('bad_response');
  });
});
