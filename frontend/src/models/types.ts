// docs/api.md에 정한 자료형. 서버 응답의 모양과 같아야 한다.

export const ITEM_STATUSES = ['wishlist', 'reserved', 'owned'] as const;

export type ItemStatus = (typeof ITEM_STATUSES)[number];

/**
 * 가격 기록의 상태. 추적을 꺼 둔 상품은 `untracked`이고, 나머지는 수집이 잘 되고 있는지를 말한다.
 * 품절은 여기 들지 않고 `sold_out`으로 따로 온다.
 */
export const DATA_STATUSES = ['ok', 'stale', 'failed', 'halted', 'untracked'] as const;

export type DataStatus = (typeof DATA_STATUSES)[number];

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
  /** 등록할 때 읽은 판매가. 가격 기록의 첫 값이다. */
  first_price: number | null;
  /** 기록된 판매가 가운데 가장 낮은 값. */
  lowest_price: number | null;
  data_status: DataStatus;
  /** 구매금액. 적지 않았으면 null. */
  purchase_price: number | null;
  /** 구매일(`2026-11-03`). 적지 않았으면 null. */
  purchase_date: string | null;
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
  /** 구매금액과 구매일. null을 보내면 지운다. */
  purchase_price?: number | null;
  purchase_date?: string | null;
}

/** 가격 기록 하나. 수집에 성공한 시점의 값이다. */
export interface PriceRecord {
  fetched_at: string;
  price: number;
  sold_out: boolean;
}

/** GET /api/items/<id>의 응답. `history`는 오래된 것이 앞에 온다. */
export interface ItemDetail {
  item: Item;
  history: PriceRecord[];
}

export interface CollectorStatus {
  requests_today: number;
  daily_limit: number;
  /** 샵의 거절 응답을 받아 오늘 수집을 멈춘 상태. */
  paused_today: boolean;
  /** 샵이 3일 연속 거절해 수집이 중지된 상태. 사용자가 풀 때까지 이어진다. */
  halted: boolean;
}

/** 한 상태에 속한 상품의 수와, 마지막으로 수집한 가격의 합. */
export interface StatusTotal {
  count: number;
  amount: number;
}

/** 한 해의 지출. 보유 상품 가운데 구매금액과 구매일을 모두 적은 것만 센다. */
export interface YearSpending {
  year: number;
  /** 그 해의 구매금액 합과 구매한 상품 수. */
  amount: number;
  count: number;
  /** 1월부터 12월까지의 구매금액 12개. */
  months: number[];
}

/** GET /api/stats의 응답. 등록한 상품을 합친 값과 수집 현황. */
export interface Stats {
  /** 살 것: 위시리스트와 예약. */
  wanted: {
    amount: number;
    /** 등록 때 대비 변동을 더한 값. 내렸으면 음수다. */
    change: number;
    wishlist: StatusTotal;
    reserved: StatusTotal;
  };
  /** 산 것: 보유. 구매금액을 적지 않은 상품은 개수에만 든다. */
  owned: {
    count: number;
    /** 구매금액의 합. */
    amount: number;
    /** 그 가운데 구매일이 올해인 것의 합. */
    this_year_amount: number;
  };
  /** 위시리스트와 예약 상품 가운데 가격이 등록 때와 다르거나 품절인 것. 최근에 등록한 상품이 앞에 온다. */
  changed_items: Item[];
  /** 연도별 지출. 구매가 있는 해만 들어 있고 최근 해가 앞에 온다. */
  spending: YearSpending[];
  collection: {
    tracked_count: number;
    tracked_limit: number;
    requests_today: number;
    daily_limit: number;
    paused_today: boolean;
    halted: boolean;
    /** 추적 중인 상품 가운데 갱신이 늦어진 것과 수집에 거듭 실패한 것의 수. */
    stale_count: number;
    failed_count: number;
    /** 마지막으로 수집에 성공한 시각. 상품이 없으면 null. */
    last_fetched_at: string | null;
  };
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

export function isDataStatus(value: unknown): value is DataStatus {
  return (DATA_STATUSES as readonly unknown[]).includes(value);
}
