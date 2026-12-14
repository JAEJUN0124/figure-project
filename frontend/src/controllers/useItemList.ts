import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toErrorMessage } from '../models/apiError';
import { isQuietListFresh, revisitAction } from '../models/freshness';
import { buildListView, matchesFind, type ListSort, type StatusFilter } from '../models/itemList';
import { fetchItemList, updateItem } from '../models/itemsApi';
import { STATUS_LABELS } from '../models/labels';
import { NAME_MAX_LENGTH, type Item, type ItemPatch, type ItemStatus } from '../models/types';

export type ListLoad = { phase: 'loading' } | { phase: 'failed' } | { phase: 'ready' };

export interface TrackedCount {
  count: number;
  limit: number;
}

interface Options {
  /** 화면 읽기 프로그램에 알릴 결과 문장. */
  announce: (text: string) => void;
}

export interface ItemListController {
  load: ListLoad;
  /** 등록한 상품 전체. 최근에 등록한 상품이 앞에 온다. */
  items: Item[];
  /** 찾는 말과 고른 상태에 맞는 상품을 고른 정렬대로 놓은 것. */
  visibleItems: Item[];
  filter: StatusFilter;
  /** 목록 안에서 찾는 말. 적는 그대로다. */
  find: string;
  sort: ListSort;
  /** 상태 고르기 옆에 붙이는 수. 찾는 동안에는 찾은 것만 센다. */
  counts: Record<StatusFilter, number>;
  /** 찾는 말에 맞는 상품이 하나도 없다. */
  nothingFound: boolean;
  /** 추적 중인 상품 수와 한도. 목록을 아직 모르면 null. */
  tracked: TrackedCount | null;
  /** 상품 번호(id)별로 그 줄 아래에 보여 줄 실패 이유. */
  rowErrors: Readonly<Record<number, string>>;
  /** 서버 응답을 기다리는 상품의 id. */
  savingIds: ReadonlySet<number>;
  setFilter: (filter: StatusFilter) => void;
  setFind: (find: string) => void;
  setSort: (sort: ListSort) => void;
  /** 처음부터 다시 불러온다. 그동안 목록 자리에는 불러오는 중 표시가 놓인다. */
  reload: () => void;
  /** 보이던 줄을 그대로 둔 채 조용히 다시 읽는다. 실패하면 앞의 값을 그대로 둔다. */
  refresh: () => void;
  addItem: (item: Item) => void;
  /** 다른 화면에서 지운 상품의 줄을 뺀다. */
  removeItem: (id: number) => void;
  rename: (id: number, name: string) => Promise<boolean>;
  changeStatus: (id: number, status: ItemStatus) => Promise<boolean>;
  setTracking: (id: number, tracking: boolean) => Promise<boolean>;
  clearRowError: (id: number) => void;
}

function without<T>(record: Readonly<Record<number, T>>, id: number): Record<number, T> {
  if (!(id in record)) {
    return record;
  }
  const next = { ...record };
  delete next[id];
  return next;
}

/** 목록 불러오기, 상태 고르기와 찾기·정렬, 상품 수정(이름·상태·추적)을 맡는다. */
export function useItemList({ announce }: Options): ItemListController {
  const [load, setLoad] = useState<ListLoad>({ phase: 'loading' });
  const [items, setItems] = useState<Item[]>([]);
  const [trackedLimit, setTrackedLimit] = useState<number | null>(null);
  const [filter, setFilter] = useState<StatusFilter>('all');
  const [find, setFind] = useState('');
  const [sort, setSort] = useState<ListSort>('recent');
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [savingIds, setSavingIds] = useState<ReadonlySet<number>>(() => new Set());
  const loadSeq = useRef(0);
  const savingRef = useRef(new Set<number>());
  // 조용히 다시 읽을지 정할 때 쓴다. 화면에 반영되기 전의 값도 알아야 해서 따로 둔다.
  const phaseRef = useRef<ListLoad['phase']>('loading');
  /** 이 화면에서 목록을 바꿀 때마다(수정, 등록, 삭제) 올린다. */
  const editSeq = useRef(0);

  const changeLoad = useCallback((next: ListLoad) => {
    phaseRef.current = next.phase;
    setLoad(next);
  }, []);

  const reload = useCallback(() => {
    const seq = ++loadSeq.current;
    changeLoad({ phase: 'loading' });
    fetchItemList().then(
      (list) => {
        if (seq !== loadSeq.current) {
          return;
        }
        setItems(list.items);
        setRowErrors({});
        setTrackedLimit(list.tracked_limit);
        changeLoad({ phase: 'ready' });
      },
      () => {
        if (seq !== loadSeq.current) {
          return;
        }
        changeLoad({ phase: 'failed' });
      },
    );
  }, [changeLoad]);

  useEffect(() => {
    reload();
  }, [reload]);

  /**
   * 하루 1회 수집이나 상세 화면에서 바뀐 값을 조용히 다시 읽는다.
   * 줄 아래의 실패 이유와 고치던 이름은 건드리지 않는다.
   */
  const refresh = useCallback(() => {
    // 처음 읽는 중이면 그 응답을 기다린다. 읽지 못한 채였다면 처음부터 다시 읽는다.
    const action = revisitAction(phaseRef.current);
    if (action === 'wait') {
      return;
    }
    if (action === 'reload') {
      reload();
      return;
    }
    const sent = { reads: ++loadSeq.current, edits: editSeq.current };
    fetchItemList().then(
      (list) => {
        // 읽는 사이에 수정이나 등록이 있었으면 이 응답이 더 옛 값일 수 있다. 버린다.
        const now = { reads: loadSeq.current, edits: editSeq.current };
        if (!isQuietListFresh(sent, now, savingRef.current.size)) {
          return;
        }
        setItems(list.items);
        setTrackedLimit(list.tracked_limit);
      },
      () => {
        // 실패하면 앞의 값을 그대로 둔다.
      },
    );
  }, [reload]);

  const addItem = useCallback((item: Item) => {
    editSeq.current += 1;
    setItems((current) => [item, ...current.filter((other) => other.id !== item.id)]);
    // 새 상품은 위시리스트로 들어온다. 다른 상태만 보고 있었다면 새 상품이 보이게 전체로 옮긴다.
    setFilter((current) => (current === 'all' || current === item.status ? current : 'all'));
    // 찾는 말에 맞지 않는 상품이면 같은 까닭으로 찾는 말을 지운다.
    setFind((current) => (matchesFind(item.name, current) ? current : ''));
  }, []);

  const removeItem = useCallback((id: number) => {
    // 읽는 중이던 조용한 읽기의 응답에는 지운 상품이 들어 있을 수 있다. 버리게 한다.
    editSeq.current += 1;
    setItems((current) => current.filter((item) => item.id !== id));
    setRowErrors((current) => without(current, id));
  }, []);

  const clearRowError = useCallback((id: number) => {
    setRowErrors((current) => without(current, id));
  }, []);

  const setRowError = useCallback((id: number, message: string) => {
    setRowErrors((current) => ({ ...current, [id]: message }));
  }, []);

  /**
   * 서버에 수정을 요청하고, 응답으로 받은 상품 객체를 화면에 반영한다.
   * 실패하면 화면의 값은 그대로 두고 그 줄의 실패 이유만 남긴다.
   */
  const patchItem = useCallback(
    async (id: number, patch: ItemPatch, describe: (updated: Item) => string): Promise<boolean> => {
      if (savingRef.current.has(id)) {
        return false;
      }
      savingRef.current.add(id);
      setSavingIds(new Set(savingRef.current));
      clearRowError(id);
      editSeq.current += 1;
      try {
        const updated = await updateItem(id, patch);
        editSeq.current += 1;
        setItems((current) => current.map((item) => (item.id === id ? updated : item)));
        announce(describe(updated));
        return true;
      } catch (caught) {
        setRowError(id, toErrorMessage(caught));
        return false;
      } finally {
        savingRef.current.delete(id);
        setSavingIds(new Set(savingRef.current));
      }
    },
    [announce, clearRowError, setRowError],
  );

  const rename = useCallback(
    async (id: number, name: string): Promise<boolean> => {
      const trimmed = name.trim();
      if (trimmed === '' || trimmed.length > NAME_MAX_LENGTH) {
        setRowError(id, `상품명을 1~${NAME_MAX_LENGTH}자로 입력해 주세요.`);
        return false;
      }
      const current = items.find((item) => item.id === id);
      if (current !== undefined && current.name === trimmed) {
        clearRowError(id);
        return true;
      }
      return patchItem(id, { name: trimmed }, (updated) => `이름을 바꿨습니다: ${updated.name}`);
    },
    [clearRowError, items, patchItem, setRowError],
  );

  const changeStatus = useCallback(
    (id: number, status: ItemStatus): Promise<boolean> => {
      const before = items.find((item) => item.id === id);
      return patchItem(id, { status }, (updated) => {
        const trackingStopped = before?.tracking === true && !updated.tracking;
        return `${updated.name} 상태: ${STATUS_LABELS[updated.status]}.${
          trackingStopped ? ' 추적이 꺼졌습니다.' : ''
        }`;
      });
    },
    [items, patchItem],
  );

  const setTracking = useCallback(
    (id: number, tracking: boolean): Promise<boolean> =>
      patchItem(
        id,
        { tracking },
        (updated) => `${updated.name} 추적을 ${updated.tracking ? '켰습니다' : '껐습니다'}.`,
      ),
    [patchItem],
  );

  // 서버의 추적 수는 추적이 켜진 상품의 수와 같다. 수정할 때마다 다시 묻지 않고 여기서 센다.
  const tracked = useMemo<TrackedCount | null>(() => {
    if (load.phase !== 'ready' || trackedLimit === null) {
      return null;
    }
    return { count: items.filter((item) => item.tracking).length, limit: trackedLimit };
  }, [items, load.phase, trackedLimit]);

  const view = useMemo(
    () => buildListView(items, { status: filter, find, sort }),
    [items, filter, find, sort],
  );

  return {
    load,
    items,
    visibleItems: view.visible,
    filter,
    find,
    sort,
    counts: view.counts,
    nothingFound: view.nothingFound,
    tracked,
    rowErrors,
    savingIds,
    setFilter,
    setFind,
    setSort,
    reload,
    refresh,
    addItem,
    removeItem,
    rename,
    changeStatus,
    setTracking,
    clearRowError,
  };
}
