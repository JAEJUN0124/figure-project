import { useCallback, useEffect, useState } from 'react';
import { pathOfPlace, placeFromPath, type Place } from '../models/route';

export interface Route {
  /** 지금 보여 줄 곳. */
  place: Place;
  /** 도구 안에서 화면을 옮겨 왔는지. 주소로 바로 열었거나 새로 고친 첫 화면이면 false다. */
  moved: boolean;
  /**
   * 화면을 옮긴다. 주소가 바뀌고 브라우저의 뒤로 가기에 남는다.
   * `replace`이면 지금 주소를 뒤로 가기에 남기지 않고 바꾼다. 지운 상품의 상세 화면을 떠날 때 쓴다.
   */
  go: (place: Place, options?: { replace?: boolean }) => void;
}

/** 주소와 화면을 맞춘다. 화면이 셋뿐이라 라우터 라이브러리 없이 브라우저 기능만 쓴다. */
export function useRoute(): Route {
  const [place, setPlace] = useState<Place>(() => placeFromPath(window.location.pathname));
  const [moved, setMoved] = useState(false);

  useEffect(() => {
    // 뒤로 가기와 앞으로 가기.
    const handlePop = () => {
      setPlace(placeFromPath(window.location.pathname));
      setMoved(true);
    };
    window.addEventListener('popstate', handlePop);
    return () => window.removeEventListener('popstate', handlePop);
  }, []);

  const go = useCallback((next: Place, options?: { replace?: boolean }) => {
    const path = pathOfPlace(next);
    if (pathOfPlace(placeFromPath(window.location.pathname)) !== path) {
      if (options?.replace === true) {
        window.history.replaceState(null, '', path);
      } else {
        window.history.pushState(null, '', path);
      }
      window.scrollTo(0, 0);
    }
    setPlace(next);
    setMoved(true);
  }, []);

  return { place, moved, go };
}
