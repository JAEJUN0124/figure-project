import { isRecord, requestJson } from './apiClient';
import { ApiError } from './apiError';
import type { SearchHit, SearchResults } from './types';

const isString = (v: unknown): v is string => typeof v === 'string';
const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

function parseHit(value: unknown): SearchHit {
  if (
    isRecord(value) &&
    isNumber(value.product_no) &&
    isString(value.name) &&
    (value.image_url === null || isString(value.image_url)) &&
    (value.price === null || isNumber(value.price)) &&
    isString(value.shop_url) &&
    typeof value.registered === 'boolean'
  ) {
    return {
      product_no: value.product_no,
      name: value.name,
      image_url: value.image_url,
      price: value.price,
      shop_url: value.shop_url,
      registered: value.registered,
    };
  }
  throw ApiError.client('bad_response');
}

/** POST /api/search — 샵의 검색 결과 첫 페이지. 서버가 샵에 요청을 한 번 보낸다. */
export async function searchProducts(keyword: string): Promise<SearchResults> {
  const body = await requestJson('POST', '/api/search', { keyword });
  if (
    isRecord(body) &&
    isString(body.keyword) &&
    (body.total === null || isNumber(body.total)) &&
    Array.isArray(body.results)
  ) {
    return {
      keyword: body.keyword,
      total: body.total,
      results: body.results.map(parseHit),
    };
  }
  throw ApiError.client('bad_response');
}
