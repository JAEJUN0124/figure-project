import { useEffect, useState } from 'react';

/** 좁은 화면의 기준. 스타일(tokens.css, 화면별 CSS)의 `max-width: 599.98px`와 같아야 한다. */
export const NARROW_SCREEN_QUERY = '(max-width: 599.98px)';

/**
 * 화면이 좁은지(너비 600px 미만). 창의 크기가 바뀌어 기준을 넘나들면 다시 알려 준다.
 * 스타일이 쓰는 것과 같은 기준이라, 스타일로 모양을 바꾸는 것과 늘 함께 바뀐다.
 */
export function useNarrowScreen(): boolean {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW_SCREEN_QUERY).matches);

  useEffect(() => {
    const media = window.matchMedia(NARROW_SCREEN_QUERY);
    const update = () => setNarrow(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);

  return narrow;
}
