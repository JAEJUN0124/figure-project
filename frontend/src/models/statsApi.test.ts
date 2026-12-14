import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { fetchStats } from './statsApi';

const ITEM = {
  id: 1,
  product_no: 26813,
  name: '[예약판매] 상품명',
  image_url: null,
  shop_url: 'https://maniahouse.co.kr/product/detail.html?product_no=26813',
  status: 'wishlist',
  tracking: true,
  price: 32900,
  sold_out: false,
  first_price: 34900,
  first_sold_out: false,
  week_ago_price: 34900,
  week_ago_sold_out: false,
  lowest_price: 32900,
  data_status: 'ok',
  quantity: 1,
  paid_amount: 0,
  last_fetched_at: '2026-11-30T04:00:12Z',
  created_at: '2026-11-29T11:20:00Z',
};

const YEAR_2026 = {
  year: 2026,
  amount: 1839000,
  count: 6,
  months: [0, 0, 189000, 0, 0, 248000, 0, 0, 399000, 259000, 744000, 0],
};

const STATS = {
  wanted: {
    amount: 1498900,
    change: 19000,
    wishlist: { count: 3, amount: 600900 },
    reserved: { count: 2, amount: 768000, paid_amount: 130000 },
  },
  owned: { count: 7, amount: 2184000, this_year_amount: 1839000 },
  changed_items: [ITEM, { ...ITEM, id: 2, status: 'reserved', price: 499000, sold_out: true }],
  spending: [
    YEAR_2026,
    { year: 2025, amount: 345000, count: 1, months: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 345000] },
  ],
  collection: {
    tracked_count: 5,
    tracked_limit: 50,
    requests_today: 5,
    daily_limit: 100,
    paused_today: false,
    halted: false,
    stale_count: 1,
    failed_count: 1,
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
    stubJson({
      ...STATS,
      extra: 1,
      owned: { ...STATS.owned, last_year_amount: 345000 },
      spending: STATS.spending.map((entry) => ({ ...entry, items: [1, 2] })),
    });

    expect(await fetchStats()).toEqual(STATS);
  });

  it('예약의 남은 금액과 이미 낸 돈을 읽는다', async () => {
    stubJson(STATS);

    expect((await fetchStats()).wanted.reserved).toEqual({
      count: 2,
      amount: 768000,
      paid_amount: 130000,
    });
  });

  it('산 것의 합계와 올해 낸 돈을 읽는다', async () => {
    stubJson(STATS);

    expect((await fetchStats()).owned).toEqual({
      count: 7,
      amount: 2184000,
      this_year_amount: 1839000,
    });
  });

  it('연도별 지출을 최근 해부터 받은 순서대로 읽는다', async () => {
    stubJson(STATS);

    const { spending } = await fetchStats();

    expect(spending.map((entry) => entry.year)).toEqual([2026, 2025]);
    expect(spending[0]).toEqual(YEAR_2026);
    expect(spending[1]?.months).toHaveLength(12);
  });

  it('결제 기록이 하나도 없는 응답도 읽는다', async () => {
    stubJson({ ...STATS, owned: { count: 2, amount: 0, this_year_amount: 0 }, spending: [] });

    const stats = await fetchStats();

    expect(stats.owned).toEqual({ count: 2, amount: 0, this_year_amount: 0 });
    expect(stats.spending).toEqual([]);
  });

  it('가격이 내려 변동이 음수이고 바뀐 상품이 없는 응답도 읽는다', async () => {
    stubJson({ ...STATS, wanted: { ...STATS.wanted, change: -2000 }, changed_items: [] });

    const stats = await fetchStats();

    expect(stats.wanted.change).toBe(-2000);
    expect(stats.changed_items).toEqual([]);
  });

  it('수집이 중지된 상태를 읽는다', async () => {
    stubJson({
      ...STATS,
      collection: { ...STATS.collection, halted: true, stale_count: 0, failed_count: 0 },
    });

    const { collection } = await fetchStats();

    expect(collection.halted).toBe(true);
    expect(collection.stale_count).toBe(0);
    expect(collection.failed_count).toBe(0);
  });

  it.each([
    ['빈 객체', {}],
    ['살 것이 빠짐', { ...STATS, wanted: undefined }],
    ['합계가 글자', { ...STATS, wanted: { ...STATS.wanted, amount: '1498900' } }],
    ['변동이 빠짐', { ...STATS, wanted: { ...STATS.wanted, change: undefined } }],
    ['변동이 글자', { ...STATS, wanted: { ...STATS.wanted, change: '+19000' } }],
    ['바뀐 상품이 빠짐', { ...STATS, changed_items: undefined }],
    ['바뀐 상품이 배열이 아님', { ...STATS, changed_items: {} }],
    ['바뀐 상품의 모양이 다름', { ...STATS, changed_items: [{ ...ITEM, data_status: undefined }] }],
    ['상태별 값이 빠짐', { ...STATS, wanted: { ...STATS.wanted, reserved: null } }],
    // 단계 5부터는 예약 상품이 이미 낸 돈이 꼭 있어야 한다.
    [
      '예약의 낸 돈이 빠짐',
      { ...STATS, wanted: { ...STATS.wanted, reserved: { count: 2, amount: 768000 } } },
    ],
    [
      '예약의 낸 돈이 글자',
      {
        ...STATS,
        wanted: { ...STATS.wanted, reserved: { count: 2, amount: 768000, paid_amount: '130000' } },
      },
    ],
    [
      '바뀐 상품에 7일 전 가격이 없음',
      { ...STATS, changed_items: [{ ...ITEM, week_ago_price: undefined }] },
    ],
    ['보유 수가 빠짐', { ...STATS, owned: { ...STATS.owned, count: undefined } }],
    // 단계 3부터는 산 것의 금액과 연도별 지출이 꼭 있어야 한다.
    ['단계 2의 보유(수만 있음)', { ...STATS, owned: { count: 7 } }],
    ['산 것의 합계가 빠짐', { ...STATS, owned: { ...STATS.owned, amount: undefined } }],
    ['올해 낸 돈이 빠짐', { ...STATS, owned: { ...STATS.owned, this_year_amount: undefined } }],
    ['올해 낸 돈이 글자', { ...STATS, owned: { ...STATS.owned, this_year_amount: '1839000' } }],
    ['연도별 지출이 빠짐', { ...STATS, spending: undefined }],
    ['연도별 지출이 배열이 아님', { ...STATS, spending: { 2026: YEAR_2026 } }],
    ['지출의 연도가 글자', { ...STATS, spending: [{ ...YEAR_2026, year: '2026' }] }],
    ['지출의 합계가 빠짐', { ...STATS, spending: [{ ...YEAR_2026, amount: undefined }] }],
    ['지출의 건수가 빠짐', { ...STATS, spending: [{ ...YEAR_2026, count: undefined }] }],
    ['월별 값이 빠짐', { ...STATS, spending: [{ ...YEAR_2026, months: undefined }] }],
    ['월별 값이 11개', { ...STATS, spending: [{ ...YEAR_2026, months: YEAR_2026.months.slice(1) }] }],
    ['월별 값이 13개', { ...STATS, spending: [{ ...YEAR_2026, months: [...YEAR_2026.months, 0] }] }],
    [
      '월별 값에 글자가 섞임',
      { ...STATS, spending: [{ ...YEAR_2026, months: YEAR_2026.months.map(String) }] },
    ],
    [
      '월별 값에 null이 섞임',
      { ...STATS, spending: [{ ...YEAR_2026, months: [null, ...YEAR_2026.months.slice(1)] }] },
    ],
    ['중지 여부가 숫자', { ...STATS, collection: { ...STATS.collection, paused_today: 0 } }],
    ['수집 중지가 빠짐', { ...STATS, collection: { ...STATS.collection, halted: undefined } }],
    ['지연 수가 빠짐', { ...STATS, collection: { ...STATS.collection, stale_count: undefined } }],
    ['실패 수가 글자', { ...STATS, collection: { ...STATS.collection, failed_count: '1' } }],
    ['수집 시각이 숫자', { ...STATS, collection: { ...STATS.collection, last_fetched_at: 0 } }],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_name, body) => {
    stubJson(body);

    const error = await catchError(fetchStats());

    expect(error.code).toBe('bad_response');
  });
});
