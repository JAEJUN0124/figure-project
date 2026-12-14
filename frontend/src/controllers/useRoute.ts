import { useCallback, useEffect, useState } from 'react';
import { canGoBackTo, entryState, pathOfPlace, placeFromPath, type Place } from '../models/route';

export interface Route {
  /** 지금 보여 줄 곳. */
  place: Place;
  /** 도구 안에서 화면을 옮겨 왔는지. 주소로 바로 열었거나 새로 고친 첫 화면이면 false다. */
  moved: boolean;
  /** 화면을 옮긴다. 주소가 바뀌고 브라우저의 뒤로 가기에 남는다. */
  go: (place: Place) => void;
  /**
   * `from` 화면을 닫고 `to`로 간다. 지운 상품의 상세 화면을 떠날 때 쓴다. 떠났으면 true.
   * - 지금 주소가 `from`이 아니면 아무것도 하지 않는다. 그사이에 사용자가 다른 화면으로 갔다.
   * - `to`에서 들어온 화면이면 뒤로 가기로 돌아간다. 같은 주소가 기록에 거듭 남지 않는다.
   * - 아니면(주소로 바로 열었거나 다른 화면에서 들어왔으면) 지금 주소를 `to`의 주소로 바꾼다.
   * 어느 쪽이든 `from`의 주소는 뒤로 가기에 남지 않는다.
   */
  leave: (from: Place, to: Place) => boolean;
}

/** 지금 주소의 경로를 화면이 쓰는 모양으로 다듬은 것. */
function currentPath(): string {
  return pathOfPlace(placeFromPath(window.location.pathname));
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

  const go = useCallback((next: Place) => {
    const path = pathOfPlace(next);
    const here = currentPath();
    if (here !== path) {
      // 어디서 왔는지 적어 둔다. 이 화면을 닫을 때 뒤로 가기로 돌아가도 되는지 아는 데 쓴다.
      window.history.pushState(entryState(here), '', path);
      window.scrollTo(0, 0);
    }
    setPlace(next);
    setMoved(true);
  }, []);

  const leave = useCallback((from: Place, to: Place): boolean => {
    if (currentPath() !== pathOfPlace(from)) {
      return false;
    }
    if (canGoBackTo(window.history.state, to)) {
      // 화면은 브라우저가 주소를 되돌린 뒤(popstate)에 바뀐다.
      window.history.back();
      return true;
    }
    // 바로 앞 항목은 그대로이므로 적어 둔 것도 그대로 둔다.
    window.history.replaceState(window.history.state, '', pathOfPlace(to));
    window.scrollTo(0, 0);
    setPlace(to);
    setMoved(true);
    return true;
  }, []);

  return { place, moved, go, leave };
}
