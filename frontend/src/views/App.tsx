import { useEffect } from 'react';
import { useRoute } from '../controllers/useRoute';
import { SCREEN_LABELS } from '../models/labels';
import { ScreenToggle } from './common/ScreenToggle';
import { ListPage } from './list/ListPage';
import { StatsPage } from './stats/StatsPage';

const APP_NAME = 'FigureVault';

/** 화면 둘(목록, 통계)과 그 사이를 오가는 토글. */
export function App() {
  const { screen, go } = useRoute();

  useEffect(() => {
    document.title = screen === 'list' ? APP_NAME : `${SCREEN_LABELS[screen]} · ${APP_NAME}`;
  }, [screen]);

  return (
    <>
      {/* 화면 아래에 떠 있지만 키보드로는 먼저 닿게 맨 앞에 둔다. */}
      <ScreenToggle screen={screen} onGo={go} />
      {/* 목록은 통계를 보는 동안에도 남겨 둔다. 돌아왔을 때 검색 결과와 고른 상태가 그대로다. */}
      <div hidden={screen !== 'list'}>
        <ListPage />
      </div>
      {/* 통계는 열 때마다 새로 읽는다. */}
      {screen === 'stats' && <StatsPage />}
    </>
  );
}
