import { requestJson } from './apiClient';
import { ApiError } from './apiError';
import { isBoolean, isNullable, isNumber, isRecord, isString } from './guards';
import type { SearchHit, SearchResults } from './types';

function parseHit(value: unknown): SearchHit {
  if (
    isRecord(value) &&
    isNumber(value.product_no) &&
    isString(value.name) &&
    isNullable(value.image_url, isString) &&
    isNullable(value.price, isNumber) &&
    isString(value.shop_url) &&
    isBoolean(value.registered)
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
    isNullable(body.total, isNumber) &&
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
