import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, toErrorMessage } from '../models/apiError';
import { isLatestResponse, revisitAction } from '../models/freshness';
import {
  addPurchase as requestAddPurchase,
  deleteItem,
  fetchItemDetail,
  removePurchase as requestRemovePurchase,
  updateItem,
} from '../models/itemsApi';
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
  QUANTITY_MAX,
  QUANTITY_MIN,
  type Item,
  type ItemDetail,
  type ItemPatch,
  type ItemPurchases,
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
 * 실패 이유를 보여 줄 자리. 이름은 상단 띠의 상품명 아래, 수량·상태·추적은 본문 첫 줄 아래,
 * 결제 기록은 그 입력칸 아래, 삭제는 삭제 버튼 아래다.
 */
export type DetailErrorPlace = 'name' | 'controls' | 'purchase' | 'delete';

export interface DetailError {
  place: DetailErrorPlace;
  message: string;
  /** 결제 기록에서 규칙에 맞지 않는 입력칸. 서버나 연결의 문제면 없다. */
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
  /** 수량을 바꾼다. 1~99를 벗어나는 값은 보내지 않는다. */
  setQuantity: (quantity: number) => Promise<boolean>;
  /** 결제 기록을 하나 더한다. 성공하면 true. */
  addPurchase: (input: PurchaseInput) => Promise<boolean>;
  /** 결제 기록을 하나 지운다. 성공하면 true. */
  removePurchase: (purchaseId: number) => Promise<boolean>;
  /** 상품과 그 가격 기록, 결제 기록을 지운다. 되돌릴 수 없다. 성공하면 true. */
  remove: () => Promise<boolean>;
  clearError: () => void;
}

/**
 * 상세 화면의 컨트롤러: 상품 하나와 가격 기록·결제 기록을 읽고, 이름·상태·추적·수량·결제 기록을
 * 고치고, 상품을 지운다. 값은 화면을 열 때와 창으로 돌아올 때 읽는다.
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
   * 서버에 바꾸는 요청을 하나 보낸다. 응답을 기다리는 동안에는 다른 요청을 받지 않는다.
   * 성공하면 `apply`가 응답을 화면에 반영하고 알릴 문장을 돌려준다(알릴 것이 없으면 null).
   * 실패하면 화면의 값은 그대로 두고 실패 이유만 남긴다.
   */
  const change = useCallback(
    async <T>(
      place: DetailErrorPlace,
      request: () => Promise<T>,
      apply: (result: T) => string | null,
    ): Promise<boolean> => {
      if (savingRef.current) {
        return false;
      }
      savingRef.current = true;
      setSaving(true);
      setError(null);
      // 먼저 보낸 조용한 읽기의 응답은 바꾸기 전의 값이다. 버리게 한다.
      seq.current += 1;
      try {
        const text = apply(await request());
        if (text !== null) {
          announce(text);
        }
        return true;
      } catch (caught) {
        setError({ place, message: toErrorMessage(caught) });
        return false;
      } finally {
        savingRef.current = false;
        setSaving(false);
      }
    },
    [announce],
  );

  /** 상품의 속성을 고치고, 응답으로 받은 상품 객체를 화면에 반영한다. */
  const patch = useCallback(
    (
      place: DetailErrorPlace,
      changes: ItemPatch,
      describe: (updated: Item) => string,
    ): Promise<boolean> =>
      change(
        place,
        () => updateItem(itemId, changes),
        (updated) => {
          setLoad((current) =>
            current.phase === 'ready'
              ? { phase: 'ready', detail: { ...current.detail, item: updated } }
              : current,
          );
          return describe(updated);
        },
      ),
    [itemId, change],
  );

  /** 결제 기록을 바꾸고, 응답으로 받은 상품과 결제 기록 전체를 화면에 반영한다. */
  const changePurchases = useCallback(
    (request: () => Promise<ItemPurchases>, done: string): Promise<boolean> =>
      change('purchase', request, ({ item: updated, purchases }) => {
        setLoad((current) =>
          current.phase === 'ready'
            ? { phase: 'ready', detail: { ...current.detail, item: updated, purchases } }
            : current,
        );
        return done;
      }),
    [change],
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

  const setQuantity = useCallback(
    async (quantity: number): Promise<boolean> => {
      if (!Number.isInteger(quantity) || quantity < QUANTITY_MIN || quantity > QUANTITY_MAX) {
        return false;
      }
      return patch('controls', { quantity }, (updated) => `수량: ${updated.quantity}개.`);
    },
    [patch],
  );

  const addPurchase = useCallback(
    async (input: PurchaseInput): Promise<boolean> => {
      // 서버와 같은 규칙으로 먼저 본다. 적을 수 있는지는 서버가 정한다.
      const parsed = parsePurchaseInput(input, localDateString(Date.now()));
      if (!parsed.ok) {
        setError({ place: 'purchase', field: parsed.field, message: parsed.message });
        return false;
      }
      return changePurchases(
        () => requestAddPurchase(itemId, parsed.purchase),
        '결제 기록을 더했습니다.',
      );
    },
    [itemId, changePurchases],
  );

  const removePurchase = useCallback(
    (purchaseId: number): Promise<boolean> =>
      changePurchases(
        () => requestRemovePurchase(itemId, purchaseId),
        '결제 기록을 지웠습니다.',
      ),
    [itemId, changePurchases],
  );

  // 지운 뒤에는 화면이 목록으로 옮겨 가므로 여기서는 값을 건드리지 않는다. 알리는 것도 목록이 한다.
  const remove = useCallback(
    (): Promise<boolean> => change('delete', () => deleteItem(itemId), () => null),
    [itemId, change],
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
    setQuantity,
    addPurchase,
    removePurchase,
    remove,
    clearError,
  };
}
