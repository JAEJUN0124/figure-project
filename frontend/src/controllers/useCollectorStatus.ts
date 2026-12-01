import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchCollectorStatus } from '../models/collectorApi';
import type { CollectorStatus } from '../models/types';

export interface CollectorStatusController {
  /** 오늘 샵에 보낸 요청 수와 수집 중지 여부. 아직 모르면 null. */
  collector: CollectorStatus | null;
  /** 샵 요청이 나갔을 수 있는 동작(등록) 뒤에 다시 읽는다. */
  refresh: () => void;
}

/**
 * 상단 띠의 오늘 요청 수(요청 n/100)를 맡는다. 화면을 열 때와 창으로 돌아올 때 읽는다.
 * 늦게 도착한 옛 응답이 새 값을 덮지 않도록 요청마다 순번을 매긴다.
 */
export function useCollectorStatus(): CollectorStatusController {
  const [collector, setCollector] = useState<CollectorStatus | null>(null);
  const seq = useRef(0);

  const refresh = useCallback(() => {
    const current = ++seq.current;
    fetchCollectorStatus().then(
      (status) => {
        if (current === seq.current) {
          setCollector(status);
        }
      },
      () => {
        // 숫자만 다시 읽는 요청이다. 실패하면 앞의 값을 그대로 둔다.
      },
    );
  }, []);

  useEffect(() => {
    refresh();
    // 날짜가 바뀌면 숫자가 0으로 돌아간다. 켜 둔 창으로 돌아올 때 다시 읽는다.
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        refresh();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [refresh]);

  return { collector, refresh };
}
