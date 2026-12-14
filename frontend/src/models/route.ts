// 화면과 주소의 대응. 화면은 목록, 통계, 상세 셋이다 (docs/screens.md 1장).

/** 화면 이동 토글에 놓이는 화면. 상세는 토글에 없고 상품명을 눌러 들어간다. */
export const SCREENS = ['list', 'stats'] as const;

export type Screen = (typeof SCREENS)[number];

export const SCREEN_PATHS: Record<Screen, string> = {
  list: '/',
  stats: '/stats',
};

/** 지금 보여 줄 곳. 상세는 어느 상품인지(id)를 함께 가진다. */
export type Place = { screen: Screen } | { screen: 'detail'; itemId: number };

/** 상세 화면의 주소: `/items/<id>`. id는 앞에 0이 없는 양의 정수다. */
const ITEM_PATH = /^\/items\/([1-9]\d*)$/;
/** 서버가 받는 가장 큰 상품 번호. 이보다 큰 번호의 상품은 있을 수 없다. */
const MAX_ITEM_ID = 2_147_483_647;

export function itemPath(itemId: number): string {
  return `/items/${itemId}`;
}

export function pathOfPlace(place: Place): string {
  return place.screen === 'detail' ? itemPath(place.itemId) : SCREEN_PATHS[place.screen];
}

/** 주소의 경로가 가리키는 곳. 모르는 경로는 목록으로 본다. */
export function placeFromPath(pathname: string): Place {
  const trimmed = pathname.replace(/\/+$/, '');
  if (trimmed === SCREEN_PATHS.stats) {
    return { screen: 'stats' };
  }
  const itemId = Number(ITEM_PATH.exec(trimmed)?.[1]);
  // 서버가 받지 않는 큰 번호는 다시 불러와도 열리지 않는다. 상품 번호로 보지 않는다.
  if (Number.isInteger(itemId) && itemId <= MAX_ITEM_ID) {
    return { screen: 'detail', itemId };
  }
  return { screen: 'list' };
}

/**
 * 화면을 옮길 때 브라우저의 방문 기록 항목에 적어 두는 것: 어느 주소에서 옮겨 왔는지.
 * 기록은 한 줄로 이어지므로, 이 값이 있으면 바로 앞 항목의 주소가 이것이다.
 */
export interface EntryState {
  from: string;
}

export function entryState(from: string): EntryState {
  return { from };
}

/**
 * 방문 기록 항목에 적힌, 옮겨 오기 전의 주소. 도구 안에서 옮겨 온 항목이 아니면 null.
 * 주소로 바로 열었거나 다른 곳의 링크로 들어온 항목에는 적힌 것이 없다.
 */
export function cameFrom(state: unknown): string | null {
  if (typeof state === 'object' && state !== null && 'from' in state) {
    const { from } = state;
    return typeof from === 'string' ? from : null;
  }
  return null;
}

/**
 * 지금 화면을 닫고 `to`로 갈 때, 뒤로 가기로 돌아가면 되는지. 바로 앞 항목이 `to`의 주소일 때다.
 * 그때는 새 항목을 만들지 않아 같은 주소가 기록에 거듭 남지 않는다.
 */
export function canGoBackTo(state: unknown, to: Place): boolean {
  return cameFrom(state) === pathOfPlace(to);
}

/** 토글에서 고른 칸으로 표시할 화면. 상세는 목록에서 들어간 화면이라 `목록`이다. */
export function toggleScreen(place: Place): Screen {
  return place.screen === 'detail' ? 'list' : place.screen;
}
