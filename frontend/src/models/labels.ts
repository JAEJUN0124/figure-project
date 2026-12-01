import type { Screen } from './route';
import { ITEM_STATUSES, type ItemStatus } from './types';

/** 화면 이동 토글에 적는 화면 이름. */
export const SCREEN_LABELS: Record<Screen, string> = {
  list: '목록',
  stats: '통계',
};

/** 상태의 화면 표시 이름. README와 화면 설계의 용어를 따른다. */
export const STATUS_LABELS: Record<ItemStatus, string> = {
  wishlist: '위시리스트',
  reserved: '예약',
  owned: '보유',
};

/** 상태를 고르는 메뉴에 넣는 항목. */
export const STATUS_OPTIONS: readonly { value: ItemStatus; label: string }[] = ITEM_STATUSES.map(
  (status) => ({ value: status, label: STATUS_LABELS[status] }),
);
