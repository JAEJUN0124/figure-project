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

export const NAME_MAX_LENGTH = 200;

export function isItemStatus(value: unknown): value is ItemStatus {
  return (ITEM_STATUSES as readonly unknown[]).includes(value);
}
