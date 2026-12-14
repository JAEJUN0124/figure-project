import { useCallback, useEffect, useRef } from 'react';
import type { CollectorStatus, DeletedItem, Item } from '../models/types';
import { useCollectorStatus } from './useCollectorStatus';
import { useItemList, type ItemListController } from './useItemList';
import { useNotice, type Notice } from './useNotice';
import { useNow } from './useNow';
import { useRegistration, type Registration } from './useRegistration';

/** 방금 지운 상품. 같은 번호의 상품이 다시 와도 새 일로 알 수 있게 순번을 함께 둔다. */
export interface RemovedItem extends DeletedItem {
  seq: number;
}

interface Options {
  /** 목록이 지금 보이는 화면인지. 다른 화면을 보는 동안에도 목록은 남아 있다. */
  shown: boolean;
  /** 상세 화면에서 방금 지운 상품. 그 줄을 목록에서 뺀다. 없으면 null. */
  removed: RemovedItem | null;
  /**
   * 바뀔 때마다 목록을 처음부터 다시 읽고 펼쳐 둔 검색 결과를 닫는다.
   * 백업에서 되돌리면 상품이 통째로 바뀐다.
   */
  reloadKey: number;
}

export interface ListScreen {
  /** 오늘 샵에 보낸 요청 수. 아직 모르면 null. */
  collector: CollectorStatus | null;
  registration: Registration;
  list: ItemListController;
  /** 방금 끝난 동작의 결과. 화면 읽기 프로그램에 알리는 데 쓴다. */
  notice: Notice;
  /** 상대 시각(`3시간 전`) 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 목록과 상단 띠의 숫자를 처음부터 다시 불러온다. */
  reload: () => void;
}

/** 목록 화면의 컨트롤러. 화면(뷰)은 이 훅이 주는 값과 동작만 쓴다. */
export function useListScreen({ shown, removed, reloadKey }: Options): ListScreen {
  const { notice, announce, clear: clearNotice } = useNotice();
  const { collector, refresh: refreshCollector } = useCollectorStatus();

  const list = useItemList({ announce });
  const { addItem, removeItem, reload: reloadList, refresh: refreshList } = list;

  const handleRegistered = useCallback(
    (item: Item) => {
      addItem(item);
      announce(`상품을 등록했습니다: ${item.name}`);
    },
    [addItem, announce],
  );

  // 검색과 실패한 등록도 샵 요청을 쓸 수 있으므로 끝나면 요청 수를 다시 읽는다.
  const registration = useRegistration({
    onRegistered: handleRegistered,
    onSettled: refreshCollector,
    announce,
  });
  const { forgetRegistered, closeSearch } = registration;

  const reload = useCallback(() => {
    reloadList();
    refreshCollector();
  }, [reloadList, refreshCollector]);

  // 상세 화면에서 지운 상품의 줄을 뺀다. 아래의 조용한 읽기보다 먼저 해서, 그 읽기가 뺀 뒤의 것이 되게 한다.
  // 펼쳐 둔 검색 결과에 그 상품이 있으면 다시 등록할 수 있게 `등록됨`도 푼다.
  useEffect(() => {
    if (removed !== null) {
      removeItem(removed.id);
      forgetRegistered(removed.productNo);
      announce(`상품을 삭제했습니다: ${removed.name}`);
    }
  }, [removed, removeItem, forgetRegistered, announce]);

  // 백업에서 되돌렸으면 상품 번호까지 모두 바뀐다. 보이던 줄을 두지 않고 처음부터 다시 읽는다.
  // 검색 결과의 `등록됨`도 되돌리기 전의 것이라 결과를 닫는다. 검색어는 입력칸에 남아 있다.
  const loadedKey = useRef(reloadKey);
  useEffect(() => {
    if (loadedKey.current !== reloadKey) {
      loadedKey.current = reloadKey;
      reload();
      closeSearch();
    }
  }, [reloadKey, reload, closeSearch]);

  // 다른 화면에서 돌아왔을 때와 창으로 돌아왔을 때 조용히 다시 읽는다. 상세 화면에서 바꾼 값,
  // 통계 화면에서 푼 수집 중지, 하루 1회 수집으로 바뀐 가격이 이때 들어온다.
  const opening = useRef(true);
  useEffect(() => {
    const justOpened = opening.current;
    opening.current = false;
    if (!shown) {
      // 숨은 동안 남아 있던 문장을 다시 보일 때 읽지 않게 치운다.
      clearNotice();
      return;
    }
    // 화면을 처음 열 때는 목록과 요청 수를 이미 읽고 있다.
    if (!justOpened) {
      refreshList();
      refreshCollector();
    }
    // 요청 수는 창으로 돌아올 때 스스로 다시 읽는다 (useCollectorStatus).
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        refreshList();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [shown, refreshList, refreshCollector, clearNotice]);

  const now = useNow();

  return { collector, registration, list, notice, now, reload };
}
