import { useCallback, useState } from 'react';
import type { CollectorStatus, Item } from '../models/types';
import { useCollectorStatus } from './useCollectorStatus';
import { useItemList, type ItemListController } from './useItemList';
import { useNow } from './useNow';
import { useRegistration, type Registration } from './useRegistration';

export interface ListScreen {
  /** 오늘 샵에 보낸 요청 수. 아직 모르면 null. */
  collector: CollectorStatus | null;
  registration: Registration;
  list: ItemListController;
  /** 방금 끝난 동작의 결과. 화면 읽기 프로그램에 알리는 데 쓴다. */
  notice: string;
  /** 상대 시각(`3시간 전`) 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 목록과 상단 띠의 숫자를 처음부터 다시 불러온다. */
  reload: () => void;
}

/** 목록 화면의 컨트롤러. 화면(뷰)은 이 훅이 주는 값과 동작만 쓴다. */
export function useListScreen(): ListScreen {
  const [notice, setNotice] = useState('');
  const { collector, refresh: refreshCollector } = useCollectorStatus();

  const list = useItemList({ announce: setNotice });
  const { addItem, reload: reloadList } = list;

  const handleRegistered = useCallback(
    (item: Item) => {
      addItem(item);
      setNotice(`상품을 등록했습니다: ${item.name}`);
    },
    [addItem],
  );

  // 검색과 실패한 등록도 샵 요청을 쓸 수 있으므로 끝나면 요청 수를 다시 읽는다.
  const registration = useRegistration({
    onRegistered: handleRegistered,
    onSettled: refreshCollector,
    announce: setNotice,
  });

  const reload = useCallback(() => {
    reloadList();
    refreshCollector();
  }, [reloadList, refreshCollector]);

  const now = useNow();

  return { collector, registration, list, notice, now, reload };
}
