// docs/api.md에 정한 자료형. 서버 응답의 모양과 같아야 한다.

export const ITEM_STATUSES = ['wishlist', 'reserved', 'owned'] as const;

export type ItemStatus = (typeof ITEM_STATUSES)[number];

export interface Item {
  id: number;
  product_no: number;
  name: string;
  image_url: string | null;
  shop_url: string;
  status: ItemStatus;
  tracking: boolean;
  price: number | null;
  sold_out: boolean | null;
  last_fetched_at: string | null;
  created_at: string;
}

export interface ItemList {
  items: Item[];
  tracked_count: number;
  tracked_limit: number;
}

/** PATCH /api/items/<id>에 보내는 값. 바꿀 속성만 넣는다. */
export interface ItemPatch {
  name?: string;
  status?: ItemStatus;
  tracking?: boolean;
}

export interface CollectorStatus {
  requests_today: number;
  daily_limit: number;
  paused_today: boolean;
}

/** 샵 검색 결과의 한 줄. `price`는 결과에 표시된 값으로 참고용이다. */
export interface SearchHit {
  product_no: number;
  name: string;
  image_url: string | null;
  price: number | null;
  shop_url: string;
  registered: boolean;
}

/** POST /api/search의 응답. `total`은 샵이 알려 준 전체 결과 수이고 모르면 null. */
export interface SearchResults {
  keyword: string;
  total: number | null;
  results: SearchHit[];
}

export const NAME_MAX_LENGTH = 200;
export const SEARCH_KEYWORD_MAX_LENGTH = 50;

export function isItemStatus(value: unknown): value is ItemStatus {
  return (ITEM_STATUSES as readonly unknown[]).includes(value);
}
