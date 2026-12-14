import { requestJson } from './apiClient';
import { ApiError } from './apiError';
import { isBoolean, isNullable, isNumber, isRecord, isString } from './guards';
import {
  isDataStatus,
  isItemStatus,
  type Item,
  type ItemDetail,
  type ItemList,
  type ItemPatch,
  type ItemPurchases,
  type NewPurchase,
  type PriceRecord,
  type Purchase,
} from './types';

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
    isNullable(value.first_sold_out, isBoolean) &&
    isNullable(value.week_ago_price, isNumber) &&
    isNullable(value.week_ago_sold_out, isBoolean) &&
    isNullable(value.lowest_price, isNumber) &&
    isDataStatus(value.data_status) &&
    isNumber(value.quantity) &&
    isNumber(value.paid_amount) &&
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
      first_sold_out: value.first_sold_out,
      week_ago_price: value.week_ago_price,
      week_ago_sold_out: value.week_ago_sold_out,
      lowest_price: value.lowest_price,
      data_status: value.data_status,
      quantity: value.quantity,
      paid_amount: value.paid_amount,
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

function parsePurchase(value: unknown): Purchase {
  if (isRecord(value) && isNumber(value.id) && isNumber(value.amount) && isString(value.date)) {
    return { id: value.id, amount: value.amount, date: value.date };
  }
  throw ApiError.client('bad_response');
}

/** 결제 기록을 더하거나 지운 뒤의 응답: 바뀐 뒤의 상품과 결제 기록 전체. */
function parseItemPurchases(body: unknown): ItemPurchases {
  if (isRecord(body) && Array.isArray(body.purchases)) {
    return { item: parseItem(body.item), purchases: body.purchases.map(parsePurchase) };
  }
  throw ApiError.client('bad_response');
}

function itemApiPath(id: number): string {
  return `/api/items/${encodeURIComponent(id)}`;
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
 * GET /api/items/<id> — 상품 하나와 그 가격 기록 전체, 결제 기록. 서버가 저장된 값만 읽는다.
 * 없는 상품이면 코드가 `item_not_found`인 오류를 던진다.
 */
export async function fetchItemDetail(id: number): Promise<ItemDetail> {
  const body = await requestJson('GET', itemApiPath(id));
  if (isRecord(body) && Array.isArray(body.history) && Array.isArray(body.purchases)) {
    return {
      item: parseItem(body.item),
      history: body.history.map(parsePriceRecord),
      purchases: body.purchases.map(parsePurchase),
    };
  }
  throw ApiError.client('bad_response');
}

/** POST /api/items — 샵에서 상품 정보를 가져오느라 10여 초가 걸릴 수 있다. */
export async function registerItem(url: string): Promise<Item> {
  return parseItem(await requestJson('POST', '/api/items', { url }));
}

/** PATCH /api/items/<id> — 서버가 돌려준 상품 객체가 바뀐 뒤의 값이다. */
export async function updateItem(id: number, patch: ItemPatch): Promise<Item> {
  return parseItem(await requestJson('PATCH', itemApiPath(id), patch));
}

/**
 * DELETE /api/items/<id> — 상품과 그 가격 기록, 결제 기록을 함께 지운다. 되돌릴 수 없다.
 * 성공한 응답(204)에는 본문이 없다.
 */
export async function deleteItem(id: number): Promise<void> {
  await requestJson('DELETE', itemApiPath(id));
}

/** POST /api/items/<id>/purchases — 결제 기록을 하나 더한다. */
export async function addPurchase(id: number, purchase: NewPurchase): Promise<ItemPurchases> {
  return parseItemPurchases(await requestJson('POST', `${itemApiPath(id)}/purchases`, purchase));
}

/** DELETE /api/items/<id>/purchases/<결제 id> — 결제 기록을 하나 지운다. 본문은 없다. */
export async function removePurchase(id: number, purchaseId: number): Promise<ItemPurchases> {
  return parseItemPurchases(
    await requestJson('DELETE', `${itemApiPath(id)}/purchases/${encodeURIComponent(purchaseId)}`),
  );
}
