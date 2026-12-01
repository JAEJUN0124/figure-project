import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, FALLBACK_MESSAGES } from './apiError';
import { searchProducts } from './searchApi';

const HIT = {
  product_no: 26873,
  name: '[예약판매] 상품명',
  image_url: 'https://maniahouse.co.kr/web/product/medium/202611/example.jpg',
  price: 79800,
  shop_url: 'https://maniahouse.co.kr/product/detail.html?product_no=26873',
  registered: false,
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

describe('searchProducts', () => {
  it('검색어를 POST 본문으로 보내고 결과를 돌려준다', async () => {
    const fetchMock = stubFetch(async () =>
      jsonResponse(200, {
        keyword: '넨도로이드 미쿠',
        total: 110,
        results: [HIT, { ...HIT, product_no: 26783, image_url: null, price: null, registered: true }],
      }),
    );

    const found = await searchProducts('넨도로이드 미쿠');

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/search');
    expect(init?.method).toBe('POST');
    expect(JSON.parse(String(init?.body))).toEqual({ keyword: '넨도로이드 미쿠' });
    expect(found.total).toBe(110);
    expect(found.results.map((hit) => [hit.product_no, hit.registered])).toEqual([
      [26873, false],
      [26783, true],
    ]);
    expect(found.results[1]?.image_url).toBeNull();
    expect(found.results[1]?.price).toBeNull();
  });

  it('결과가 없고 전체 수를 모르는 응답도 받는다', async () => {
    stubFetch(async () => jsonResponse(200, { keyword: '없는 이름', total: null, results: [] }));

    await expect(searchProducts('없는 이름')).resolves.toEqual({
      keyword: '없는 이름',
      total: null,
      results: [],
    });
  });

  it.each([
    ['results가 배열이 아님', { keyword: 'a', total: 1, results: {} }],
    ['keyword 없음', { total: 1, results: [] }],
    ['total이 문자열', { keyword: 'a', total: '1', results: [] }],
    ['줄에 shop_url 없음', { keyword: 'a', total: 1, results: [{ ...HIT, shop_url: undefined }] }],
    ['줄의 registered가 불리언이 아님', { keyword: 'a', total: 1, results: [{ ...HIT, registered: 1 }] }],
    ['줄의 가격이 문자열', { keyword: 'a', total: 1, results: [{ ...HIT, price: '79,800' }] }],
  ])('모양이 다른 응답(%s)은 읽지 못한 응답으로 본다', async (_label, body) => {
    stubFetch(async () => jsonResponse(200, body));

    const error = await catchError(searchProducts('a'));

    expect(error.code).toBe('bad_response');
    expect(error.message).toBe(FALLBACK_MESSAGES.bad_response);
  });

  it('서버가 준 오류 문구를 그대로 전한다', async () => {
    stubFetch(async () =>
      jsonResponse(502, {
        error: {
          code: 'search_parse_failed',
          message: '검색 결과를 읽지 못했습니다. 상품 주소를 붙여 넣어 등록해 주세요.',
        },
      }),
    );

    const error = await catchError(searchProducts('미쿠'));

    expect(error.code).toBe('search_parse_failed');
    expect(error.status).toBe(502);
    expect(error.message).toBe('검색 결과를 읽지 못했습니다. 상품 주소를 붙여 넣어 등록해 주세요.');
  });
});
