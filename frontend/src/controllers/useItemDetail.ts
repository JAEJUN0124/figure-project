import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, toErrorMessage } from '../models/apiError';
import { isLatestResponse, revisitAction } from '../models/freshness';
import { fetchItemDetail, updateItem } from '../models/itemsApi';
import { STATUS_LABELS } from '../models/labels';
import type { ChartPeriod } from '../models/priceChart';
import {
  localDateString,
  parsePurchaseInput,
  type PurchaseField,
  type PurchaseInput,
} from '../models/purchase';
import {
  NAME_MAX_LENGTH,
  type Item,
  type ItemDetail,
  type ItemPatch,
  type ItemStatus,
} from '../models/types';
import { useNotice, type Notice } from './useNotice';
import { useNow } from './useNow';

export type DetailLoad =
  | { phase: 'loading' }
  | { phase: 'failed' }
  /** 그 번호의 상품이 없다. */
  | { phase: 'missing' }
  | { phase: 'ready'; detail: ItemDetail };

/**
 * 실패 이유를 보여 줄 자리. 이름은 상단 띠의 상품명 아래, 상태와 추적은 본문 첫 줄 아래,
 * 구매 기록은 그 입력칸 아래다.
 */
export type DetailErrorPlace = 'name' | 'controls' | 'purchase';

export interface DetailError {
  place: DetailErrorPlace;
  message: string;
  /** 구매 기록에서 규칙에 맞지 않는 입력칸. 서버나 연결의 문제면 없다. */
  field?: PurchaseField;
}

export interface DetailScreen {
  load: DetailLoad;
  /** 그래프에 보여 줄 기간. 처음에는 전체다. */
  period: ChartPeriod;
  /** 상대 시각과 그래프의 오늘을 정하는 현재 시각(ms). */
  now: number;
  /** 서버 응답을 기다리는 중. */
  saving: boolean;
  error: DetailError | null;
  /** 방금 끝난 동작의 결과. 같은 결과가 거듭 나와도(같은 값을 다시 저장) 매번 알린다. */
  notice: Notice;
  setPeriod: (period: ChartPeriod) => void;
  /** 처음부터 다시 불러온다. */
  reload: () => void;
  rename: (name: string) => Promise<boolean>;
  changeStatus: (status: ItemStatus) => Promise<boolean>;
  setTracking: (tracking: boolean) => Promise<boolean>;
  /** 구매금액과 구매일을 저장한다. 구매금액을 비웠으면 기록을 지운다. 성공하면 true. */
  savePurchase: (input: PurchaseInput) => Promise<boolean>;
  clearError: () => void;
}

/**
 * 상세 화면의 컨트롤러: 상품 하나와 가격 기록을 읽고, 이름·상태·추적·구매 기록을 고친다.
 * 값은 화면을 열 때와 창으로 돌아올 때 읽는다.
 */
export function useItemDetail(itemId: number): DetailScreen {
  const [load, setLoad] = useState<DetailLoad>({ phase: 'loading' });
  const [period, setPeriod] = useState<ChartPeriod>('all');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<DetailError | null>(null);
  const { notice, announce } = useNotice();
  // 요청마다 순번을 매겨, 늦게 도착한 옛 응답이 새 값을 덮지 않게 한다. 수정도 순번을 올린다.
  const seq = useRef(0);
  const savingRef = useRef(false);
  const phaseRef = useRef<DetailLoad['phase']>('loading');

  const changeLoad = useCallback((next: DetailLoad) => {
    phaseRef.current = next.phase;
    setLoad(next);
  }, []);

  /** `quiet`이면 보이던 값을 그대로 두고 읽는다. 실패해도 앞의 값을 지우지 않는다. */
  const read = useCallback(
    (quiet: boolean) => {
      // 조용히 읽는 것은 값이 보이고 있고 수정을 기다리지 않을 때만 한다 (models/freshness.ts).
      if (quiet && revisitAction(phaseRef.current, savingRef.current) !== 'quiet') {
        return;
      }
      const current = ++seq.current;
      if (!quiet) {
        changeLoad({ phase: 'loading' });
      }
      fetchItemDetail(itemId).then(
        (detail) => {
          if (isLatestResponse(current, seq.current)) {
            changeLoad({ phase: 'ready', detail });
          }
        },
        (caught) => {
          if (!isLatestResponse(current, seq.current) || quiet) {
            return;
          }
          const missing = caught instanceof ApiError && caught.code === 'item_not_found';
          changeLoad({ phase: missing ? 'missing' : 'failed' });
        },
      );
    },
    [itemId, changeLoad],
  );

  const reload = useCallback(() => read(false), [read]);

  useEffect(() => {
    read(false);
    // 켜 둔 동안 하루 1회 수집이 돌았을 수 있다. 창으로 돌아올 때 다시 읽는다.
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        read(true);
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [read]);

  const clearError = useCallback(() => setError(null), []);

  /**
   * 서버에 수정을 요청하고, 응답으로 받은 상품 객체를 화면에 반영한다.
   * 실패하면 화면의 값은 그대로 두고 실패 이유만 남긴다.
   */
  const patch = useCallback(
    async (
      place: DetailErrorPlace,
      changes: ItemPatch,
      describe: (updated: Item) => string,
    ): Promise<boolean> => {
      if (savingRef.current) {
        return false;
      }
      savingRef.current = true;
      setSaving(true);
      setError(null);
      // 먼저 보낸 조용한 읽기의 응답은 수정 전의 값이다. 버리게 한다.
      seq.current += 1;
      try {
        const updated = await updateItem(itemId, changes);
        setLoad((current) =>
          current.phase === 'ready'
            ? { phase: 'ready', detail: { ...current.detail, item: updated } }
            : current,
        );
        announce(describe(updated));
        return true;
      } catch (caught) {
        setError({ place, message: toErrorMessage(caught) });
        return false;
      } finally {
        savingRef.current = false;
        setSaving(false);
      }
    },
    [itemId, announce],
  );

  const item = load.phase === 'ready' ? load.detail.item : null;

  const rename = useCallback(
    async (name: string): Promise<boolean> => {
      const trimmed = name.trim();
      if (trimmed === '' || trimmed.length > NAME_MAX_LENGTH) {
        setError({ place: 'name', message: `상품명을 1~${NAME_MAX_LENGTH}자로 입력해 주세요.` });
        return false;
      }
      if (item !== null && item.name === trimmed) {
        setError(null);
        return true;
      }
      return patch('name', { name: trimmed }, (updated) => `이름을 바꿨습니다: ${updated.name}`);
    },
    [item, patch],
  );

  const changeStatus = useCallback(
    (status: ItemStatus): Promise<boolean> =>
      patch('controls', { status }, (updated) => {
        const trackingStopped = item?.tracking === true && !updated.tracking;
        return `상태: ${STATUS_LABELS[updated.status]}.${
          trackingStopped ? ' 추적이 꺼졌습니다.' : ''
        }`;
      }),
    [item, patch],
  );

  const setTracking = useCallback(
    (tracking: boolean): Promise<boolean> =>
      patch(
        'controls',
        { tracking },
        (updated) => `추적을 ${updated.tracking ? '켰습니다' : '껐습니다'}.`,
      ),
    [patch],
  );

  const savePurchase = useCallback(
    async (input: PurchaseInput): Promise<boolean> => {
      // 서버와 같은 규칙으로 먼저 본다. 저장할 수 있는지는 서버가 정한다.
      const parsed = parsePurchaseInput(input, localDateString(Date.now()));
      if (!parsed.ok) {
        setError({ place: 'purchase', field: parsed.field, message: parsed.message });
        return false;
      }
      return patch('purchase', parsed.patch, (updated) =>
        updated.purchase_price === null && updated.purchase_date === null
          ? '구매 기록을 지웠습니다.'
          : '구매 기록을 저장했습니다.',
      );
    },
    [patch],
  );

  const now = useNow();

  return {
    load,
    period,
    now,
    saving,
    error,
    notice,
    setPeriod,
    reload,
    rename,
    changeStatus,
    setTracking,
    savePurchase,
    clearError,
  };
}
