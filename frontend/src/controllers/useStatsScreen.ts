import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchStats } from '../models/statsApi';
import type { Stats } from '../models/types';
import { useNow } from './useNow';

export type StatsLoad =
  | { phase: 'loading' }
  | { phase: 'failed' }
  | { phase: 'ready'; stats: Stats };

export interface StatsScreen {
  load: StatsLoad;
  /** 상대 시각(`3시간 전`) 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 처음부터 다시 불러온다. */
  reload: () => void;
}

/** 통계 화면의 컨트롤러. 화면을 열 때와 창으로 돌아올 때 값을 읽는다. */
export function useStatsScreen(): StatsScreen {
  const [load, setLoad] = useState<StatsLoad>({ phase: 'loading' });
  const seq = useRef(0);

  /** `quiet`이면 보이던 값을 그대로 두고 읽는다. 실패해도 앞의 값을 지우지 않는다. */
  const read = useCallback((quiet: boolean) => {
    const current = ++seq.current;
    if (!quiet) {
      setLoad({ phase: 'loading' });
    }
    fetchStats().then(
      (stats) => {
        if (current === seq.current) {
          setLoad({ phase: 'ready', stats });
        }
      },
      () => {
        if (current === seq.current && !quiet) {
          setLoad({ phase: 'failed' });
        }
      },
    );
  }, []);

  const reload = useCallback(() => read(false), [read]);

  useEffect(() => {
    read(false);
    // 날짜가 바뀌면 오늘 요청 수가 0으로 돌아간다. 켜 둔 창으로 돌아올 때 다시 읽는다.
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        read(true);
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [read]);

  const now = useNow();

  return { load, now, reload };
}
