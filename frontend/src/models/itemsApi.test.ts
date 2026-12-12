import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { fetchItemDetail, fetchItemList, parseItem, updateItem } from './itemsApi';

const ITEM = {
  id: 1,
  product_no: 26813,
  name: '[예약판매] 상품명',
  image_url: 'https://maniahouse.co.kr/web/product/big/202611/example.jpg',
  shop_url: 'https://maniahouse.co.kr/product/detail.html?product_no=26813',
  status: 'wishlist',
  tracking: true,
  price: 32900,
  sold_out: false,
  first_price: 34900,
  lowest_price: 32900,
  data_status: 'ok',
  purchase_price: null,
  purchase_date: null,
  last_fetched_at: '2026-11-30T04:00:12Z',
  created_at: '2026-11-29T11:20:00Z',
};

const HISTORY = [
  { fetched_at: '2026-11-29T11:20:00Z', price: 34900, sold_out: false },
  { fetched_at: '2026-11-30T04:00:12Z', price: 32900, sold_out: true },
];

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function stubFetch(impl: (...args: Parameters<typeof fetch>) => Promise<Response>) {
  const mock = vi.fn(impl);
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

function catchParseError(value: unknown): ApiError {
  try {
    parseItem(value);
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

describe('parseItem', () => {
  it('상품 객체를 그대로 읽고, 응답에 없는 값은 버린다', () => {
    expect(parseItem({ ...ITEM, extra: 1 })).toEqual(ITEM);
  });

  it('구매 기록과 가격 기록의 값을 함께 읽는다', () => {
    const item = parseItem({
      ...ITEM,
      status: 'owned',
      tracking: false,
      data_status: 'untracked',
      purchase_price: 330000,
      purchase_date: '2026-11-03',
    });
    expect(item.data_status).toBe('untracked');
    expect(item.purchase_price).toBe(330000);
    expect(item.purchase_date).toBe('2026-11-03');
  });

  it('가격을 아직 모르는 상품도 읽는다', () => {
    const item = parseItem({
      ...ITEM,
      price: null,
      sold_out: null,
      first_price: null,
      lowest_price: null,
      last_fetched_at: null,
    });
    expect(item.first_price).toBeNull();
    expect(item.lowest_price).toBeNull();
  });

  it.each(['ok', 'stale', 'failed', 'halted', 'untracked'])('데이터 상태 %s를 읽는다', (status) => {
    expect(parseItem({ ...ITEM, data_status: status }).data_status).toBe(status);
  });

  it.each([
    ['등록 때 가격이 빠짐', { ...ITEM, first_price: undefined }],
    ['등록 때 가격이 글자', { ...ITEM, first_price: '34900' }],
    ['최저가가 빠짐', { ...ITEM, lowest_price: undefined }],
    ['데이터 상태가 빠짐', { ...ITEM, data_status: undefined }],
    ['모르는 데이터 상태', { ...ITEM, data_status: 'paused' }],
    ['구매금액이 빠짐', { ...ITEM, purchase_price: undefined }],
    ['구매금액이 글자', { ...ITEM, purchase_price: '330000' }],
    ['구매일이 빠짐', { ...ITEM, purchase_date: undefined }],
    ['구매일이 숫자', { ...ITEM, purchase_date: 20261103 }],
    ['상품이 아님', null],
  ])('모양이 다른 값은 읽지 못한 응답으로 본다: %s', (_name, value) => {
    expect(catchParseError(value).code).toBe('bad_response');
  });
});

describe('fetchItemList', () => {
  it('목록의 상품마다 단계 2의 값을 담는다', async () => {
    stubFetch(async () =>
      jsonResponse(200, {
        items: [ITEM, { ...ITEM, id: 2, data_status: 'stale' }],
        tracked_count: 2,
        tracked_limit: 50,
      }),
    );

    const list = await fetchItemList();

    expect(list.items.map((item) => item.data_status)).toEqual(['ok', 'stale']);
    expect(list.items[0]?.first_price).toBe(34900);
  });

  it('상품 하나라도 모양이 다르면 목록 전체를 읽지 못한 응답으로 본다', async () => {
    stubFetch(async () =>
      jsonResponse(200, {
        items: [ITEM, { ...ITEM, id: 2, lowest_price: undefined }],
        tracked_count: 2,
        tracked_limit: 50,
      }),
    );

    expect((await catchError(fetchItemList())).code).toBe('bad_response');
  });
});

describe('fetchItemDetail', () => {
  it('상품과 가격 기록을 GET으로 읽는다', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(200, { item: ITEM, history: HISTORY }));

    const detail = await fetchItemDetail(1);

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1');
    expect(init?.method).toBe('GET');
    expect(init?.body).toBeUndefined();
    expect(detail).toEqual({ item: ITEM, history: HISTORY });
  });

  it('가격 기록이 없는 상품도 읽는다', async () => {
    stubFetch(async () => jsonResponse(200, { item: ITEM, history: [] }));

    expect((await fetchItemDetail(1)).history).toEqual([]);
  });

  it('기록에서 응답에 없는 값은 버린다', async () => {
    stubFetch(async () =>
      jsonResponse(200, { item: ITEM, history: [{ ...HISTORY[0], id: 9 }], extra: true }),
    );

    expect(await fetchItemDetail(1)).toEqual({ item: ITEM, history: [HISTORY[0]] });
  });

  it.each([
    ['빈 객체', {}],
    ['상품이 빠짐', { history: HISTORY }],
    ['기록이 빠짐', { item: ITEM }],
    ['기록이 배열이 아님', { item: ITEM, history: {} }],
    ['상품에 데이터 상태가 없음', { item: { ...ITEM, data_status: undefined }, history: [] }],
    ['기록의 시각이 빠짐', { item: ITEM, history: [{ price: 34900, sold_out: false }] }],
    ['기록의 가격이 없음', { item: ITEM, history: [{ ...HISTORY[0], price: null }] }],
    ['기록의 가격이 글자', { item: ITEM, history: [{ ...HISTORY[0], price: '34,900' }] }],
    ['기록의 품절 여부가 숫자', { item: ITEM, history: [{ ...HISTORY[0], sold_out: 0 }] }],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_name, body) => {
    stubFetch(async () => jsonResponse(200, body));

    expect((await catchError(fetchItemDetail(1))).code).toBe('bad_response');
  });

  it('없는 상품이면 서버가 준 코드를 그대로 전한다', async () => {
    stubFetch(async () =>
      jsonResponse(404, {
        error: {
          code: 'item_not_found',
          message: '상품을 찾을 수 없습니다. 목록을 새로 고쳐 주세요.',
        },
      }),
    );

    const error = await catchError(fetchItemDetail(404));

    expect(error.code).toBe('item_not_found');
    expect(error.status).toBe(404);
  });
});

describe('updateItem', () => {
  it('구매 기록은 구매금액과 구매일을 함께 보낸다', async () => {
    const saved = { ...ITEM, status: 'owned', purchase_price: 330000, purchase_date: '2026-11-03' };
    const fetchMock = stubFetch(async () => jsonResponse(200, saved));

    const item = await updateItem(1, { purchase_price: 330000, purchase_date: '2026-11-03' });

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1');
    expect(init?.method).toBe('PATCH');
    expect(JSON.parse(String(init?.body))).toEqual({
      purchase_price: 330000,
      purchase_date: '2026-11-03',
    });
    expect(item.purchase_price).toBe(330000);
    expect(item.purchase_date).toBe('2026-11-03');
  });

  it('기록을 지울 때는 둘 다 null로 보낸다', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(200, ITEM));

    await updateItem(1, { purchase_price: null, purchase_date: null });

    const [, init] = fetchMock.mock.calls[0] ?? [];
    expect(init?.body).toBe(JSON.stringify({ purchase_price: null, purchase_date: null }));
  });
});
