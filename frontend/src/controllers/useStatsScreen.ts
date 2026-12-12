import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toErrorMessage } from '../models/apiError';
import { resumeCollector } from '../models/collectorApi';
import { countChanges, matchesChangeFilter, type ChangeFilter } from '../models/priceChange';
import { fetchStats } from '../models/statsApi';
import type { Item, Stats, YearSpending } from '../models/types';
import { useNow } from './useNow';

export type StatsLoad =
  | { phase: 'loading' }
  | { phase: 'failed' }
  | { phase: 'ready'; stats: Stats };

/** 가격 변동 구역: 고른 것과, 거기에 해당하는 상품. */
export interface PriceChangeList {
  filter: ChangeFilter;
  /** 고르기 옆에 붙이는 수. 아직 모르면 null. */
  counts: Record<ChangeFilter, number> | null;
  /** 가격이 등록 때와 다르거나 품절인 상품이 하나도 없다. */
  empty: boolean;
  /** 고른 것에 해당하는 상품. */
  items: Item[];
  setFilter: (filter: ChangeFilter) => void;
}

/** 월별 지출 구역: 구매 기록이 있는 해와, 고른 해의 지출. */
export interface SpendingByYear {
  /** 고를 수 있는 해. 최근 해가 앞에 온다. 아직 모르면 null. */
  years: number[] | null;
  /** 고른 해의 지출. 처음에는 가장 최근 해다. 구매 기록이 하나도 없으면 null. */
  selected: YearSpending | null;
  selectYear: (year: number) => void;
}

/** 3일 연속 거절로 걸린 수집 중지를 푸는 동작. */
export interface CollectorResume {
  /** 서버 응답을 기다리는 중. */
  busy: boolean;
  /** 버튼 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 중지를 풀고 통계를 다시 읽는다. 성공하면 true. */
  run: () => Promise<boolean>;
}

export interface StatsScreen {
  load: StatsLoad;
  changes: PriceChangeList;
  spending: SpendingByYear;
  resume: CollectorResume;
  /** 방금 끝난 동작의 결과. 화면 읽기 프로그램에 알리는 데 쓴다. */
  notice: string;
  /** 상대 시각(`3시간 전`) 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 처음부터 다시 불러온다. */
  reload: () => void;
}

const NO_ITEMS: Item[] = [];

/** 통계 화면의 컨트롤러. 화면을 열 때와 창으로 돌아올 때 값을 읽는다. */
export function useStatsScreen(): StatsScreen {
  const [load, setLoad] = useState<StatsLoad>({ phase: 'loading' });
  const [filter, setFilter] = useState<ChangeFilter>('all');
  // 고른 해. 고르기 전에는 null이고, 그때는 가장 최근 해를 보여 준다.
  const [year, selectYear] = useState<number | null>(null);
  const [resuming, setResuming] = useState(false);
  const [resumeError, setResumeError] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const seq = useRef(0);
  const resumingRef = useRef(false);
  const phaseRef = useRef<StatsLoad['phase']>('loading');

  const changeLoad = useCallback((next: StatsLoad) => {
    phaseRef.current = next.phase;
    setLoad(next);
  }, []);

  /** `quiet`이면 보이던 값을 그대로 두고 읽는다. 실패해도 앞의 값을 지우지 않는다. */
  const read = useCallback(
    (quiet: boolean) => {
      // 처음 읽는 중이거나 읽지 못한 화면에서는 조용히 읽지 않는다. 그 응답을 가로채면
      // 조용한 읽기가 실패했을 때 화면이 불러오는 중에 머문다.
      if (quiet && phaseRef.current !== 'ready') {
        return;
      }
      const current = ++seq.current;
      if (!quiet) {
        changeLoad({ phase: 'loading' });
      }
      fetchStats().then(
        (stats) => {
          if (current === seq.current) {
            changeLoad({ phase: 'ready', stats });
          }
        },
        () => {
          if (current === seq.current && !quiet) {
            changeLoad({ phase: 'failed' });
          }
        },
      );
    },
    [changeLoad],
  );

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

  const runResume = useCallback(async (): Promise<boolean> => {
    if (resumingRef.current) {
      return false;
    }
    resumingRef.current = true;
    setResuming(true);
    setResumeError(null);
    try {
      const collector = await resumeCollector();
      // 먼저 보낸 읽기의 응답은 풀기 전의 값이다. 버리게 한다.
      seq.current += 1;
      // 응답으로 받은 수집 현황을 바로 반영하고, 상품별 상태는 통계를 다시 읽어 맞춘다.
      setLoad((current) =>
        current.phase === 'ready'
          ? {
              phase: 'ready',
              stats: {
                ...current.stats,
                collection: { ...current.stats.collection, ...collector },
              },
            }
          : current,
      );
      setNotice('수집을 다시 켰습니다.');
      read(true);
      return true;
    } catch (caught) {
      setResumeError(toErrorMessage(caught));
      return false;
    } finally {
      resumingRef.current = false;
      setResuming(false);
    }
  }, [read]);

  const changedItems = load.phase === 'ready' ? load.stats.changed_items : null;

  const changes = useMemo<PriceChangeList>(() => {
    if (changedItems === null) {
      return { filter, counts: null, empty: false, items: NO_ITEMS, setFilter };
    }
    return {
      filter,
      counts: countChanges(changedItems),
      empty: changedItems.length === 0,
      items: changedItems.filter((item) => matchesChangeFilter(item, filter)),
      setFilter,
    };
  }, [changedItems, filter]);

  const yearly = load.phase === 'ready' ? load.stats.spending : null;

  const spending = useMemo<SpendingByYear>(() => {
    if (yearly === null) {
      return { years: null, selected: null, selectYear };
    }
    return {
      years: yearly.map((entry) => entry.year),
      // 고른 해의 기록이 다시 읽은 뒤에 없어졌으면 가장 최근 해로 돌아간다.
      selected: yearly.find((entry) => entry.year === year) ?? yearly[0] ?? null,
      selectYear,
    };
  }, [yearly, year]);

  const resume = useMemo<CollectorResume>(
    () => ({ busy: resuming, error: resumeError, run: runResume }),
    [resuming, resumeError, runResume],
  );

  const now = useNow();

  return { load, changes, spending, resume, notice, now, reload };
}
