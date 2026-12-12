import { isRecord, requestJson } from './apiClient';
import { ApiError } from './apiError';
import {
  isDataStatus,
  isItemStatus,
  type Item,
  type ItemDetail,
  type ItemList,
  type ItemPatch,
  type PriceRecord,
} from './types';

function isNullable<T>(value: unknown, check: (v: unknown) => v is T): value is T | null {
  return value === null || check(value);
}

const isString = (v: unknown): v is string => typeof v === 'string';
const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const isBoolean = (v: unknown): v is boolean => typeof v === 'boolean';

/** 응답이 상품 객체 모양인지 확인한다. 아니면 읽지 못한 응답으로 본다. */
export function parseItem(value: unknown): Item {
  if (
    isRecord(value) &&
    isNumber(value.id) &&
    isNumber(value.product_no) &&
    isString(value.name) &&
    isNullable(value.image_url, isString) &&
    isString(value.shop_url) &&
    isItemStatus(value.status) &&
    isBoolean(value.tracking) &&
    isNullable(value.price, isNumber) &&
    isNullable(value.sold_out, isBoolean) &&
    isNullable(value.first_price, isNumber) &&
    isNullable(value.lowest_price, isNumber) &&
    isDataStatus(value.data_status) &&
    isNullable(value.purchase_price, isNumber) &&
    isNullable(value.purchase_date, isString) &&
    isNullable(value.last_fetched_at, isString) &&
    isString(value.created_at)
  ) {
    return {
      id: value.id,
      product_no: value.product_no,
      name: value.name,
      image_url: value.image_url,
      shop_url: value.shop_url,
      status: value.status,
      tracking: value.tracking,
      price: value.price,
      sold_out: value.sold_out,
      first_price: value.first_price,
      lowest_price: value.lowest_price,
      data_status: value.data_status,
      purchase_price: value.purchase_price,
      purchase_date: value.purchase_date,
      last_fetched_at: value.last_fetched_at,
      created_at: value.created_at,
    };
  }
  throw ApiError.client('bad_response');
}

function parsePriceRecord(value: unknown): PriceRecord {
  if (
    isRecord(value) &&
    isString(value.fetched_at) &&
    isNumber(value.price) &&
    isBoolean(value.sold_out)
  ) {
    return { fetched_at: value.fetched_at, price: value.price, sold_out: value.sold_out };
  }
  throw ApiError.client('bad_response');
}

/** GET /api/items */
export async function fetchItemList(): Promise<ItemList> {
  const body = await requestJson('GET', '/api/items');
  if (
    isRecord(body) &&
    Array.isArray(body.items) &&
    isNumber(body.tracked_count) &&
    isNumber(body.tracked_limit)
  ) {
    return {
      items: body.items.map(parseItem),
      tracked_count: body.tracked_count,
      tracked_limit: body.tracked_limit,
    };
  }
  throw ApiError.client('bad_response');
}

/**
 * GET /api/items/<id> — 상품 하나와 그 가격 기록 전체. 서버가 저장된 값만 읽는다.
 * 없는 상품이면 코드가 `item_not_found`인 오류를 던진다.
 */
export async function fetchItemDetail(id: number): Promise<ItemDetail> {
  const body = await requestJson('GET', `/api/items/${encodeURIComponent(id)}`);
  if (isRecord(body) && Array.isArray(body.history)) {
    return { item: parseItem(body.item), history: body.history.map(parsePriceRecord) };
  }
  throw ApiError.client('bad_response');
}

/** POST /api/items — 샵에서 상품 정보를 가져오느라 10여 초가 걸릴 수 있다. */
export async function registerItem(url: string): Promise<Item> {
  return parseItem(await requestJson('POST', '/api/items', { url }));
}

/** PATCH /api/items/<id> — 서버가 돌려준 상품 객체가 바뀐 뒤의 값이다. */
export async function updateItem(id: number, patch: ItemPatch): Promise<Item> {
  return parseItem(await requestJson('PATCH', `/api/items/${encodeURIComponent(id)}`, patch));
}
