import { useCallback, useEffect, useState } from 'react';
import { SCREEN_PATHS, screenFromPath, type Screen } from '../models/route';

export interface Route {
  /** 지금 보여 줄 화면. */
  screen: Screen;
  /** 화면을 옮긴다. 주소가 바뀌고 브라우저의 뒤로 가기에 남는다. */
  go: (screen: Screen) => void;
}

/** 주소와 화면을 맞춘다. 화면이 둘뿐이라 라우터 라이브러리 없이 브라우저 기능만 쓴다. */
export function useRoute(): Route {
  const [screen, setScreen] = useState<Screen>(() => screenFromPath(window.location.pathname));

  useEffect(() => {
    // 뒤로 가기와 앞으로 가기.
    const handlePop = () => setScreen(screenFromPath(window.location.pathname));
    window.addEventListener('popstate', handlePop);
    return () => window.removeEventListener('popstate', handlePop);
  }, []);

  const go = useCallback((next: Screen) => {
    if (screenFromPath(window.location.pathname) !== next) {
      window.history.pushState(null, '', SCREEN_PATHS[next]);
      window.scrollTo(0, 0);
    }
    setScreen(next);
  }, []);

  return { screen, go };
}
