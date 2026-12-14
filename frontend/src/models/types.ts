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
  /** 등록할 때 읽은 품절 여부. */
  first_sold_out: boolean | null;
  /** 7일 전의 판매가. 등록한 지 7일이 안 됐으면 가격 기록의 첫 값이다. */
  week_ago_price: number | null;
  /** 7일 전의 품절 여부. */
  week_ago_sold_out: boolean | null;
  /** 기록된 판매가 가운데 가장 낮은 값. */
  lowest_price: number | null;
  data_status: DataStatus;
  /** 수량. 1~99이고 처음에는 1이다. */
  quantity: number;
  /** 이 상품의 결제 기록을 모두 더한 값. 없으면 0. */
  paid_amount: number;
  last_fetched_at: string | null;
  created_at: string;
}

/** 지운 상품에서 다른 화면이 알아야 하는 것. 지운 뒤에는 서버에 물어볼 수 없어 화면이 넘겨준다. */
export interface DeletedItem {
  id: number;
  name: string;
  /** 샵의 상품 번호. 펼쳐 둔 검색 결과에서 그 줄의 `등록됨`을 푸는 데 쓴다. */
  productNo: number;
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
  quantity?: number;
}

/** 가격 기록 하나. 수집에 성공한 시점의 값이다. */
export interface PriceRecord {
  fetched_at: string;
  price: number;
  sold_out: boolean;
}

/** 결제 기록 하나: 낸 돈과 낸 날(`2026-10-02`). */
export interface Purchase {
  id: number;
  amount: number;
  date: string;
}

/** POST /api/items/<id>/purchases에 보내는 값. */
export interface NewPurchase {
  amount: number;
  date: string;
}

/**
 * GET /api/items/<id>의 응답. `history`는 오래된 것이 앞에 오고,
 * `purchases`는 낸 날이 이른 것이 앞에 온다.
 */
export interface ItemDetail {
  item: Item;
  history: PriceRecord[];
  purchases: Purchase[];
}

/** 결제 기록을 더하거나 지운 뒤의 응답: 바뀐 뒤의 상품과 결제 기록 전체. */
export interface ItemPurchases {
  item: Item;
  purchases: Purchase[];
}

export interface CollectorStatus {
  requests_today: number;
  daily_limit: number;
  /** 샵의 거절 응답을 받아 오늘 수집을 멈춘 상태. */
  paused_today: boolean;
  /** 샵이 3일 연속 거절해 수집이 중지된 상태. 사용자가 풀 때까지 이어진다. */
  halted: boolean;
}

/** 한 상태에 속한 상품의 수량을 더한 값과, 살 금액의 합. */
export interface StatusTotal {
  count: number;
  amount: number;
}

/** 예약 상품의 합. `amount`는 이미 낸 돈을 뺀 남은 금액이다. */
export interface ReservedTotal extends StatusTotal {
  /** 예약 상품의 결제 기록을 더한 값. */
  paid_amount: number;
}

/** 한 해의 지출. 예약과 보유 상품의 결제 기록을 낸 날의 해와 달로 나눠 더한 것이다. */
export interface YearSpending {
  year: number;
  /** 그 해에 낸 돈의 합과 결제 건수. */
  amount: number;
  count: number;
  /** 1월부터 12월까지 낸 돈 12개. */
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
    reserved: ReservedTotal;
  };
  /** 산 것. */
  owned: {
    /** 보유 상품의 수량을 더한 값. */
    count: number;
    /** 예약과 보유 상품의 결제 기록을 모두 더한 값. */
    amount: number;
    /** 그 가운데 낸 날이 올해인 것의 합. */
    this_year_amount: number;
  };
  /**
   * 위시리스트와 예약 상품 가운데 가격이나 품절 여부가 등록 때 또는 7일 전과 다른 것.
   * 최근에 등록한 상품이 앞에 온다. 기준을 고르고 종류로 나누는 것은 화면이 한다 (models/priceChange.ts).
   */
  changed_items: Item[];
  /** 연도별 지출. 결제가 있는 해만 들어 있고 최근 해가 앞에 온다. */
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

/**
 * GET /api/settings의 응답. Windows용 실행 파일로 띄웠을 때만 쓸 수 있는 설정 둘이다.
 * null은 지금 실행 방식에서는 쓸 수 없는 설정이라는 뜻이고, 화면은 그 설정을 보여 주지 않는다.
 */
export interface Settings {
  /** Windows에 로그인할 때 자동으로 실행하는지. */
  autostart: boolean | null;
  /** 가격 내림과 재입고를 Windows 알림으로 띄우는지. */
  notify: boolean | null;
}

export type SettingKey = keyof Settings;

/** PATCH /api/settings에 보내는 값. 바꿀 속성만 넣는다. */
export type SettingsPatch = Partial<Record<SettingKey, boolean>>;

/** 백업 파일에 들어 있는 것의 수. 확인과 되돌리기의 응답이 같은 모양이다. */
export interface BackupSummary {
  /** 백업을 받은 시각. */
  exported_at: string;
  items: number;
  prices: number;
  purchases: number;
}

export const NAME_MAX_LENGTH = 200;
/** 수량의 범위. */
export const QUANTITY_MIN = 1;
export const QUANTITY_MAX = 99;
export const SEARCH_KEYWORD_MAX_LENGTH = 50;

export function isItemStatus(value: unknown): value is ItemStatus {
  return (ITEM_STATUSES as readonly unknown[]).includes(value);
}

export function isDataStatus(value: unknown): value is DataStatus {
  return (DATA_STATUSES as readonly unknown[]).includes(value);
}
