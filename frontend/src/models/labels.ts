import type { Screen } from './route';
import { ITEM_STATUSES, type DataStatus, type ItemStatus, type SettingKey } from './types';

export const APP_NAME = 'FigureVault';

/** 브라우저 탭의 제목. 목록은 도구 이름만 적고, 나머지는 화면 이름이나 상품명을 앞에 붙인다. */
export function documentTitle(name: string | null): string {
  return name === null ? APP_NAME : `${name} · ${APP_NAME}`;
}

/** 화면 이동 토글에 적는 화면 이름. */
export const SCREEN_LABELS: Record<Screen, string> = {
  list: '목록',
  stats: '통계',
};

/** 상태의 화면 표시 이름. 기획서와 화면 설계의 용어를 따른다. */
export const STATUS_LABELS: Record<ItemStatus, string> = {
  wishlist: '위시리스트',
  reserved: '예약',
  owned: '보유',
};

/** 상태를 고르는 메뉴에 넣는 항목. */
export const STATUS_OPTIONS: readonly { value: ItemStatus; label: string }[] = ITEM_STATUSES.map(
  (status) => ({ value: status, label: STATUS_LABELS[status] }),
);

/** 가격 기록에 문제가 있을 때 적는 말. 정상이거나 추적을 꺼 둔 상품에는 적지 않는다(null). */
export const DATA_STATUS_LABELS: Record<DataStatus, string | null> = {
  ok: null,
  untracked: null,
  stale: '갱신 지연',
  failed: '수집 실패',
  halted: '수집 중지',
};

/** 통계 화면 수집 구역의 스위치 이름. */
export const SETTING_LABELS: Record<SettingKey, string> = {
  autostart: '시작할 때 실행',
  notify: '변동 알림',
};
