import { useCallback, useEffect } from 'react';
import { useRoute } from '../controllers/useRoute';
import { documentTitle, SCREEN_LABELS } from '../models/labels';
import { toggleScreen, type Screen } from '../models/route';
import { ScreenToggle } from './common/ScreenToggle';
import { DetailPage } from './detail/DetailPage';
import { ListPage } from './list/ListPage';
import { StatsPage } from './stats/StatsPage';

/** 화면 셋(목록, 통계, 상세)과 그 사이를 오가는 토글. */
export function App() {
  const { place, go } = useRoute();
  const { screen } = place;

  const goScreen = useCallback((target: Screen) => go({ screen: target }), [go]);
  const openItem = useCallback((itemId: number) => go({ screen: 'detail', itemId }), [go]);

  useEffect(() => {
    // 상세 화면의 제목은 상품명을 아는 상세 화면이 정한다.
    if (screen !== 'detail') {
      document.title = documentTitle(screen === 'list' ? null : SCREEN_LABELS[screen]);
    }
  }, [screen]);

  return (
    <>
      {/* 화면 아래에 떠 있지만 키보드로는 먼저 닿게 맨 앞에 둔다. */}
      <ScreenToggle screen={toggleScreen(place)} exact={screen !== 'detail'} onGo={goScreen} />
      {/* 목록은 다른 화면을 보는 동안에도 남겨 둔다. 돌아왔을 때 검색 결과와 고른 상태가 그대로다. */}
      <div hidden={screen !== 'list'}>
        <ListPage shown={screen === 'list'} onOpenItem={openItem} />
      </div>
      {/* 통계와 상세는 열 때마다 새로 읽는다. */}
      {screen === 'stats' && <StatsPage onOpenItem={openItem} />}
      {place.screen === 'detail' && <DetailPage key={place.itemId} itemId={place.itemId} />}
    </>
  );
}
