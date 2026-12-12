import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toErrorMessage } from '../models/apiError';
import { resumeCollector } from '../models/collectorApi';
import { isLatestResponse, revisitAction } from '../models/freshness';
import { countChanges, matchesChangeFilter, type ChangeFilter } from '../models/priceChange';
import { fetchStats } from '../models/statsApi';
import type { Item, Stats, YearSpending } from '../models/types';
import { useNotice, type Notice } from './useNotice';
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

interface Options {
  /** 통계가 지금 보이는 화면인지. 한 번 연 뒤로는 다른 화면을 보는 동안에도 남아 있다. */
  shown: boolean;
}

export interface StatsScreen {
  load: StatsLoad;
  changes: PriceChangeList;
  spending: SpendingByYear;
  resume: CollectorResume;
  /** 방금 끝난 동작의 결과. 화면 읽기 프로그램에 알리는 데 쓴다. */
  notice: Notice;
  /** 상대 시각(`3시간 전`) 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 처음부터 다시 불러온다. */
  reload: () => void;
}

const NO_ITEMS: Item[] = [];

/**
 * 통계 화면의 컨트롤러. 처음 열 때 값을 읽고, 다른 화면에서 돌아올 때와 창으로 돌아올 때 다시 읽는다.
 * 다시 읽는 동안에는 보이던 값과 고른 것(변동 종류, 해)을 그대로 둔다.
 */
export function useStatsScreen({ shown }: Options): StatsScreen {
  const [load, setLoad] = useState<StatsLoad>({ phase: 'loading' });
  const [filter, setFilter] = useState<ChangeFilter>('all');
  // 고른 해. 고르기 전에는 null이고, 그때는 가장 최근 해를 보여 준다.
  const [year, selectYear] = useState<number | null>(null);
  const [resuming, setResuming] = useState(false);
  const [resumeError, setResumeError] = useState<string | null>(null);
  const { notice, announce, clear: clearNotice } = useNotice();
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
      // 조용히 읽는 것은 값이 보이고 있을 때만 한다 (models/freshness.ts).
      if (quiet && revisitAction(phaseRef.current) !== 'quiet') {
        return;
      }
      const current = ++seq.current;
      if (!quiet) {
        changeLoad({ phase: 'loading' });
      }
      fetchStats().then(
        (stats) => {
          if (isLatestResponse(current, seq.current)) {
            changeLoad({ phase: 'ready', stats });
          }
        },
        () => {
          if (isLatestResponse(current, seq.current) && !quiet) {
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
  }, [read]);

  // 다른 화면에서 돌아왔을 때와 창으로 돌아왔을 때 다시 읽는다. 상세 화면에서 바꾼 값이 이때 들어오고,
  // 날짜가 바뀌어 0으로 돌아간 오늘 요청 수도 이때 맞춰진다.
  const opening = useRef(true);
  useEffect(() => {
    const justOpened = opening.current;
    opening.current = false;
    if (!shown) {
      // 숨은 동안 남아 있던 문장을 다시 보일 때 읽지 않게 치운다.
      clearNotice();
      return;
    }
    const revisit = () => {
      const action = revisitAction(phaseRef.current);
      if (action !== 'wait') {
        read(action === 'quiet');
      }
    };
    // 화면을 처음 열 때는 이미 읽고 있다.
    if (!justOpened) {
      revisit();
    }
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        revisit();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [shown, read, clearNotice]);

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
      announce('수집을 다시 켰습니다.');
      read(true);
      return true;
    } catch (caught) {
      setResumeError(toErrorMessage(caught));
      return false;
    } finally {
      resumingRef.current = false;
      setResuming(false);
    }
  }, [read, announce]);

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
