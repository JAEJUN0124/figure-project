import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import {
  addPurchase,
  deleteItem,
  fetchItemDetail,
  fetchItemList,
  parseItem,
  removePurchase,
  updateItem,
} from './itemsApi';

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

const HISTORY = [
  { fetched_at: '2026-11-29T11:20:00Z', price: 34900, sold_out: false },
  { fetched_at: '2026-11-30T04:00:12Z', price: 32900, sold_out: true },
];

const PURCHASES = [
  { id: 3, amount: 30000, date: '2026-10-02' },
  { id: 7, amount: 100000, date: '2026-11-20' },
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

  it('수량과 낸 돈, 7일 전의 값을 함께 읽는다', () => {
    const item = parseItem({
      ...ITEM,
      status: 'reserved',
      first_sold_out: true,
      week_ago_price: 33900,
      week_ago_sold_out: true,
      quantity: 2,
      paid_amount: 130000,
    });
    expect(item.quantity).toBe(2);
    expect(item.paid_amount).toBe(130000);
    expect(item.first_sold_out).toBe(true);
    expect(item.week_ago_price).toBe(33900);
    expect(item.week_ago_sold_out).toBe(true);
  });

  it('v0.1의 구매금액과 구매일은 읽지 않는다', () => {
    const item = parseItem({ ...ITEM, purchase_price: 330000, purchase_date: '2026-11-03' });
    expect(item).toEqual(ITEM);
  });

  it('가격을 아직 모르는 상품도 읽는다', () => {
    const item = parseItem({
      ...ITEM,
      price: null,
      sold_out: null,
      first_price: null,
      first_sold_out: null,
      week_ago_price: null,
      week_ago_sold_out: null,
      lowest_price: null,
      last_fetched_at: null,
    });
    expect(item.first_price).toBeNull();
    expect(item.first_sold_out).toBeNull();
    expect(item.week_ago_price).toBeNull();
    expect(item.week_ago_sold_out).toBeNull();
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
    ['등록 때 품절 여부가 빠짐', { ...ITEM, first_sold_out: undefined }],
    ['등록 때 품절 여부가 숫자', { ...ITEM, first_sold_out: 0 }],
    ['7일 전 가격이 빠짐', { ...ITEM, week_ago_price: undefined }],
    ['7일 전 가격이 글자', { ...ITEM, week_ago_price: '34900' }],
    ['7일 전 품절 여부가 빠짐', { ...ITEM, week_ago_sold_out: undefined }],
    ['수량이 빠짐', { ...ITEM, quantity: undefined }],
    ['수량이 없음', { ...ITEM, quantity: null }],
    ['수량이 글자', { ...ITEM, quantity: '2' }],
    ['낸 돈이 빠짐', { ...ITEM, paid_amount: undefined }],
    ['낸 돈이 없음', { ...ITEM, paid_amount: null }],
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
  it('상품과 가격 기록, 결제 기록을 GET으로 읽는다', async () => {
    const fetchMock = stubFetch(async () =>
      jsonResponse(200, { item: ITEM, history: HISTORY, purchases: PURCHASES }),
    );

    const detail = await fetchItemDetail(1);

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1');
    expect(init?.method).toBe('GET');
    expect(init?.body).toBeUndefined();
    expect(detail).toEqual({ item: ITEM, history: HISTORY, purchases: PURCHASES });
  });

  it('가격 기록과 결제 기록이 없는 상품도 읽는다', async () => {
    stubFetch(async () => jsonResponse(200, { item: ITEM, history: [], purchases: [] }));

    const detail = await fetchItemDetail(1);

    expect(detail.history).toEqual([]);
    expect(detail.purchases).toEqual([]);
  });

  it('기록에서 응답에 없는 값은 버린다', async () => {
    stubFetch(async () =>
      jsonResponse(200, {
        item: ITEM,
        history: [{ ...HISTORY[0], id: 9 }],
        purchases: [{ ...PURCHASES[0], note: '예약금' }],
        extra: true,
      }),
    );

    expect(await fetchItemDetail(1)).toEqual({
      item: ITEM,
      history: [HISTORY[0]],
      purchases: [PURCHASES[0]],
    });
  });

  it.each([
    ['빈 객체', {}],
    ['상품이 빠짐', { history: HISTORY, purchases: [] }],
    ['기록이 빠짐', { item: ITEM, purchases: [] }],
    ['기록이 배열이 아님', { item: ITEM, history: {}, purchases: [] }],
    [
      '상품에 데이터 상태가 없음',
      { item: { ...ITEM, data_status: undefined }, history: [], purchases: [] },
    ],
    [
      '기록의 시각이 빠짐',
      { item: ITEM, history: [{ price: 34900, sold_out: false }], purchases: [] },
    ],
    [
      '기록의 가격이 없음',
      { item: ITEM, history: [{ ...HISTORY[0], price: null }], purchases: [] },
    ],
    [
      '기록의 가격이 글자',
      { item: ITEM, history: [{ ...HISTORY[0], price: '34,900' }], purchases: [] },
    ],
    [
      '기록의 품절 여부가 숫자',
      { item: ITEM, history: [{ ...HISTORY[0], sold_out: 0 }], purchases: [] },
    ],
    // 단계 5부터는 결제 기록이 꼭 있어야 한다.
    ['결제 기록이 빠짐', { item: ITEM, history: HISTORY }],
    ['결제 기록이 배열이 아님', { item: ITEM, history: HISTORY, purchases: {} }],
    [
      '결제의 번호가 빠짐',
      { item: ITEM, history: [], purchases: [{ amount: 30000, date: '2026-10-02' }] },
    ],
    [
      '결제의 금액이 글자',
      { item: ITEM, history: [], purchases: [{ ...PURCHASES[0], amount: '30,000' }] },
    ],
    [
      '결제의 날짜가 없음',
      { item: ITEM, history: [], purchases: [{ ...PURCHASES[0], date: null }] },
    ],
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
  it('수량은 수량만 보낸다', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(200, { ...ITEM, quantity: 2 }));

    const item = await updateItem(1, { quantity: 2 });

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1');
    expect(init?.method).toBe('PATCH');
    expect(init?.body).toBe(JSON.stringify({ quantity: 2 }));
    expect(item.quantity).toBe(2);
  });
});

describe('deleteItem', () => {
  it('DELETE로 보내고, 본문이 없는 응답(204)을 성공으로 본다', async () => {
    const fetchMock = stubFetch(async () => new Response(null, { status: 204 }));

    await expect(deleteItem(1)).resolves.toBeUndefined();

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1');
    expect(init?.method).toBe('DELETE');
    expect(init?.body).toBeUndefined();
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

    expect((await catchError(deleteItem(404))).code).toBe('item_not_found');
  });
});

describe('addPurchase', () => {
  const PAID = { ...ITEM, status: 'reserved', paid_amount: 130000 };

  it('금액과 날짜를 POST로 보내고 바뀐 뒤의 상품과 결제 기록 전체를 읽는다', async () => {
    const fetchMock = stubFetch(async () =>
      jsonResponse(201, { item: PAID, purchases: PURCHASES }),
    );

    const result = await addPurchase(1, { amount: 100000, date: '2026-11-20' });

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1/purchases');
    expect(init?.method).toBe('POST');
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' });
    expect(init?.body).toBe(JSON.stringify({ amount: 100000, date: '2026-11-20' }));
    expect(result).toEqual({ item: PAID, purchases: PURCHASES });
  });

  it('50건을 채웠으면 서버가 준 문구를 그대로 전한다', async () => {
    stubFetch(async () =>
      jsonResponse(409, {
        error: {
          code: 'purchase_limit',
          message: '결제 기록은 상품마다 50건까지 적을 수 있습니다.',
        },
      }),
    );

    const error = await catchError(addPurchase(1, { amount: 1, date: '2026-11-20' }));

    expect(error.code).toBe('purchase_limit');
    expect(error.message).toBe('결제 기록은 상품마다 50건까지 적을 수 있습니다.');
  });

  it.each([
    ['빈 객체', {}],
    ['상품이 빠짐', { purchases: PURCHASES }],
    ['결제 기록이 빠짐', { item: PAID }],
    ['결제 기록이 배열이 아님', { item: PAID, purchases: null }],
    ['결제의 모양이 다름', { item: PAID, purchases: [{ id: 3, amount: 30000 }] }],
    ['상품의 낸 돈이 빠짐', { item: { ...PAID, paid_amount: undefined }, purchases: PURCHASES }],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_name, body) => {
    stubFetch(async () => jsonResponse(201, body));

    const error = await catchError(addPurchase(1, { amount: 1, date: '2026-11-20' }));

    expect(error.code).toBe('bad_response');
  });
});

describe('removePurchase', () => {
  it('본문 없이 DELETE로 보내고 바뀐 뒤의 상품과 결제 기록 전체를 읽는다', async () => {
    const left = { item: { ...ITEM, paid_amount: 30000 }, purchases: [PURCHASES[0]] };
    const fetchMock = stubFetch(async () => jsonResponse(200, left));

    const result = await removePurchase(1, 7);

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1/purchases/7');
    expect(init?.method).toBe('DELETE');
    expect(init?.body).toBeUndefined();
    expect(result).toEqual(left);
  });

  it('그 상품에 없는 결제이면 서버가 준 코드를 그대로 전한다', async () => {
    stubFetch(async () =>
      jsonResponse(404, {
        error: {
          code: 'purchase_not_found',
          message: '결제 기록을 찾을 수 없습니다. 화면을 새로 고쳐 주세요.',
        },
      }),
    );

    expect((await catchError(removePurchase(1, 99))).code).toBe('purchase_not_found');
  });
});
