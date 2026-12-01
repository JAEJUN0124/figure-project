// 화면과 주소의 대응. 화면은 목록과 통계 둘이다 (docs/screens.md 1장).

export const SCREENS = ['list', 'stats'] as const;

export type Screen = (typeof SCREENS)[number];

export const SCREEN_PATHS: Record<Screen, string> = {
  list: '/',
  stats: '/stats',
};

/** 주소의 경로가 가리키는 화면. 모르는 경로는 목록으로 본다. */
export function screenFromPath(pathname: string): Screen {
  const trimmed = pathname.replace(/\/+$/, '');
  return trimmed === SCREEN_PATHS.stats ? 'stats' : 'list';
}
