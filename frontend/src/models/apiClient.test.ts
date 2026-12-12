import { afterEach, describe, expect, it, vi } from 'vitest';
import { requestJson } from './apiClient';
import { ApiError, FALLBACK_MESSAGES } from './apiError';
import { fetchItemList, registerItem, updateItem } from './itemsApi';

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
  lowest_price: 32900,
  data_status: 'ok',
  purchase_price: null,
  purchase_date: null,
  last_fetched_at: '2026-11-30T04:00:12Z',
  created_at: '2026-11-29T11:20:00Z',
};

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

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('requestJson', () => {
  it('오류 응답의 문구와 코드를 그대로 전한다', async () => {
    stubFetch(async () =>
      jsonResponse(409, { error: { code: 'duplicate_item', message: '이미 등록한 상품입니다.' } }),
    );
    const error = await catchError(requestJson('POST', '/api/items', { url: 'x' }));
    expect(error.code).toBe('duplicate_item');
    expect(error.message).toBe('이미 등록한 상품입니다.');
    expect(error.status).toBe(409);
  });

  it('JSON이 아닌 오류 응답에는 일반 문구를 쓴다', async () => {
    stubFetch(async () => new Response('<html>Bad Gateway</html>', { status: 502 }));
    const error = await catchError(requestJson('GET', '/api/items'));
    expect(error.code).toBe('bad_response');
    expect(error.message).toBe(FALLBACK_MESSAGES.bad_response);
    expect(error.status).toBe(502);
  });

  it('형식이 다른 오류 본문에도 일반 문구를 쓴다', async () => {
    stubFetch(async () => jsonResponse(422, { detail: [{ msg: 'field required' }] }));
    const error = await catchError(requestJson('PATCH', '/api/items/1', {}));
    expect(error.message).toBe(FALLBACK_MESSAGES.bad_response);
  });

  it('연결하지 못하면 연결 실패 문구를 쓴다', async () => {
    stubFetch(async () => {
      throw new TypeError('Failed to fetch');
    });
    const error = await catchError(requestJson('GET', '/api/items'));
    expect(error.code).toBe('network_error');
    expect(error.message).toBe(FALLBACK_MESSAGES.network_error);
    expect(error.status).toBeNull();
  });

  it('성공했지만 JSON이 아니면 읽지 못한 응답으로 본다', async () => {
    stubFetch(async () => new Response('<!doctype html>', { status: 200 }));
    const error = await catchError(requestJson('GET', '/api/items'));
    expect(error.code).toBe('bad_response');
  });
});

describe('itemsApi', () => {
  it('등록은 상대 주소로 JSON 본문을 보낸다', async () => {
    const mock = stubFetch(async () => jsonResponse(201, ITEM));
    const item = await registerItem(ITEM.shop_url);
    expect(item).toEqual(ITEM);

    const [path, init] = mock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items');
    expect(init?.method).toBe('POST');
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' });
    expect(init?.body).toBe(JSON.stringify({ url: ITEM.shop_url }));
  });

  it('수정은 바꿀 속성만 보내고 서버가 준 상품을 돌려준다', async () => {
    const owned = { ...ITEM, status: 'owned', tracking: false };
    const mock = stubFetch(async () => jsonResponse(200, owned));
    const item = await updateItem(1, { status: 'owned' });
    expect(item.tracking).toBe(false);

    const [path, init] = mock.mock.calls[0] ?? [];
    expect(path).toBe('/api/items/1');
    expect(init?.method).toBe('PATCH');
    expect(init?.body).toBe(JSON.stringify({ status: 'owned' }));
  });

  it('목록 조회는 본문 없이 보낸다', async () => {
    const mock = stubFetch(async () =>
      jsonResponse(200, { items: [ITEM], tracked_count: 1, tracked_limit: 50 }),
    );
    const list = await fetchItemList();
    expect(list.items).toHaveLength(1);
    expect(list.tracked_limit).toBe(50);

    const [, init] = mock.mock.calls[0] ?? [];
    expect(init?.method).toBe('GET');
    expect(init?.body).toBeUndefined();
    expect(init?.headers).not.toHaveProperty('Content-Type');
  });

  it('상품 모양이 아닌 응답은 읽지 못한 응답으로 본다', async () => {
    stubFetch(async () => jsonResponse(200, { ...ITEM, status: 'sold' }));
    const error = await catchError(updateItem(1, { tracking: false }));
    expect(error.code).toBe('bad_response');
  });
});
