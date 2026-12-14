import { useCallback, useEffect, useRef, useState } from 'react';
import type { RemovedItem } from '../controllers/useListScreen';
import { useRoute } from '../controllers/useRoute';
import { documentTitle, SCREEN_LABELS } from '../models/labels';
import { toggleScreen, type Screen } from '../models/route';
import type { DeletedItem } from '../models/types';
import { ScreenToggle } from './common/ScreenToggle';
import { DetailPage } from './detail/DetailPage';
import { ListPage } from './list/ListPage';
import { StatsPage } from './stats/StatsPage';

/** 상세 화면으로 들어간 자리: 어느 화면의 어느 상품명 링크를 눌렀는지. */
interface Origin {
  screen: Screen;
  link: HTMLElement;
}

/** 화면 셋(목록, 통계, 상세)과 그 사이를 오가는 토글. */
export function App() {
  const { place, moved, go, leave } = useRoute();
  const { screen } = place;

  // 통계는 처음 열 때 만들고, 그 뒤로는 목록처럼 다른 화면을 보는 동안에도 남겨 둔다.
  const [statsOpened, setStatsOpened] = useState(screen === 'stats');
  if (screen === 'stats' && !statsOpened) {
    setStatsOpened(true);
  }

  const origin = useRef<Origin | null>(null);
  const openItem = useCallback(
    (from: Screen, itemId: number, link: HTMLElement) => {
      origin.current = { screen: from, link };
      go({ screen: 'detail', itemId });
    },
    [go],
  );
  const openFromList = useCallback(
    (itemId: number, link: HTMLElement) => openItem('list', itemId, link),
    [openItem],
  );
  const openFromStats = useCallback(
    (itemId: number, link: HTMLElement) => openItem('stats', itemId, link),
    [openItem],
  );
  const goScreen = useCallback((target: Screen) => go({ screen: target }), [go]);

  // 상세 화면에서 상품을 지우면 목록에서 그 줄을 빼고 목록으로 간다.
  // 지운 상품의 주소는 뒤로 가기에 남기지 않는다. 돌아가도 없는 상품이다.
  const [removed, setRemoved] = useState<RemovedItem | null>(null);
  const handleDeleted = useCallback(
    (item: DeletedItem) => {
      setRemoved((previous) => ({ ...item, seq: (previous?.seq ?? 0) + 1 }));
      // 응답을 기다리는 사이에 사용자가 다른 화면으로 갔으면 끌고 오지 않는다. 줄만 뺀다.
      const left = leave({ screen: 'detail', itemId: item.id }, { screen: 'list' });
      if (left) {
        // 눌렀던 상품명 링크는 줄과 함께 사라진다. 초점을 그리로 돌려놓지 않는다.
        origin.current = null;
      }
    },
    [leave],
  );

  // 백업에서 되돌리면 상품이 통째로 바뀌고 상품 번호(id)도 새로 붙는다. 목록은 처음부터 다시 읽고,
  // 열려 있던 상세 화면도 새로 읽는다. 옛 번호로 남은 화면의 버튼이 다른 상품을 고치지 않게 한다.
  const [restoreCount, setRestoreCount] = useState(0);
  const handleRestored = useCallback(() => setRestoreCount((count) => count + 1), []);

  useEffect(() => {
    // 상세 화면의 제목은 상품명을 아는 상세 화면이 정한다.
    if (screen !== 'detail') {
      document.title = documentTitle(screen === 'list' ? null : SCREEN_LABELS[screen]);
    }
  }, [screen]);

  // 상세 화면에서 들어왔던 화면으로 돌아오면(토글이든 뒤로 가기든) 눌렀던 상품명 링크로 초점을 돌려놓는다.
  // 그 줄이 그사이에 목록에서 빠졌으면 그대로 둔다.
  const previousScreen = useRef(screen);
  useEffect(() => {
    const leaving = previousScreen.current;
    previousScreen.current = screen;
    const from = origin.current;
    if (leaving === 'detail' && from !== null && from.screen === screen && from.link.isConnected) {
      from.link.focus();
    }
  }, [screen]);

  return (
    <>
      {/* 화면 아래에 떠 있지만 키보드로는 먼저 닿게 맨 앞에 둔다. */}
      <ScreenToggle screen={toggleScreen(place)} exact={screen !== 'detail'} onGo={goScreen} />
      {/*
        목록과 통계는 다른 화면을 보는 동안에도 남겨 둔다. 돌아왔을 때 검색 결과, 고른 것, 스크롤 위치가
        그대로다. 값은 돌아올 때마다 조용히 다시 읽는다. 숨긴 화면의 알림은 읽히지 않는다.
      */}
      <div hidden={screen !== 'list'}>
        <ListPage
          shown={screen === 'list'}
          removed={removed}
          reloadKey={restoreCount}
          onOpenItem={openFromList}
        />
      </div>
      {statsOpened && (
        <div hidden={screen !== 'stats'}>
          <StatsPage
            shown={screen === 'stats'}
            onOpenItem={openFromStats}
            onRestored={handleRestored}
          />
        </div>
      )}
      {/* 상세는 열 때마다 새로 읽는다. 백업에서 되돌렸을 때도 새로 읽는다(되돌리는 사이에 연 화면 포함). */}
      {place.screen === 'detail' && (
        <DetailPage
          key={`${place.itemId}:${restoreCount}`}
          itemId={place.itemId}
          moved={moved}
          onDeleted={handleDeleted}
        />
      )}
    </>
  );
}
