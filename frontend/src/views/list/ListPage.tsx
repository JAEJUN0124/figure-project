import { useEffect, useRef } from 'react';
import { useListScreen, type RemovedItem } from '../../controllers/useListScreen';
import { STATUS_FILTERS, type StatusFilter } from '../../models/itemList';
import { STATUS_LABELS } from '../../models/labels';
import type { ItemStatus } from '../../models/types';
import { focusIfLostSoon } from '../common/focus';
import { LiveNotice } from '../common/LiveNotice';
import { PageShell } from '../common/PageShell';
import { TextFilters, textFilterId } from '../common/TextFilters';
import { Counters } from './Counters';
import { ItemRow } from './ItemRow';
import { EmptyFilter, EmptyList, ListLoadFailed, ListSkeleton, NothingFound } from './ListStates';
import { ListTools } from './ListTools';
import { RegisterForm } from './RegisterForm';

const FILTER_ID_PREFIX = 'status-filter';
const FILTER_LABELS: Record<StatusFilter, string> = { all: '전체', ...STATUS_LABELS };

/** 초점을 가진 요소가 화면에서 사라졌으면 고른 상태 버튼으로 초점을 옮긴다. */
function focusFilterIfFocusLost(filter: StatusFilter) {
  focusIfLostSoon(() => document.getElementById(textFilterId(FILTER_ID_PREFIX, filter)));
}

interface Props {
  /** 목록이 지금 보이는 화면인지. 다른 화면을 보는 동안에도 목록은 남아 있다. */
  shown: boolean;
  /** 상세 화면에서 방금 지운 상품. 그 줄을 목록에서 뺀다. 없으면 null. */
  removed: RemovedItem | null;
  /** 바뀔 때마다 목록을 처음부터 다시 읽는다. 백업에서 되돌렸을 때 바뀐다. */
  reloadKey: number;
  /** 상품명을 눌렀을 때 상세 화면으로 옮긴다. */
  onOpenItem: (itemId: number, link: HTMLElement) => void;
}

/** 목록 화면 (docs/screens.md 2장): 등록 영역, 상태 고르기와 찾기·정렬, 상품 목록. */
export function ListPage({ shown, removed, reloadKey, onOpenItem }: Props) {
  const { collector, registration, list, notice, now, reload } = useListScreen({
    shown,
    removed,
    reloadKey,
  });
  const { load, filter } = list;

  // 상품을 지우고 돌아오면 눌렀던 상품명 링크가 줄과 함께 사라진다. 초점을 상태 버튼으로 옮긴다.
  // 뒤로 가기로 돌아올 때는 목록이 조금 늦게 보이므로, 보이게 된 때에 지운 상품마다 한 번만 옮긴다.
  const focusedAfter = useRef<RemovedItem | null>(null);
  useEffect(() => {
    if (shown && removed !== null && focusedAfter.current !== removed) {
      focusedAfter.current = removed;
      focusFilterIfFocusLost(filter);
    }
    // 고른 상태를 바꿀 때는 옮기지 않으므로 `filter`는 넣지 않는다.
  }, [shown, removed]);

  // 찾는 중에 이름을 고치면 그 줄이 찾는 말에 맞지 않게 되어 사라질 수 있다.
  // 그 줄에 있던 초점을 잃었으면 상태 버튼으로 옮긴다.
  const handleRename = async (id: number, name: string) => {
    const renamed = await list.rename(id, name);
    if (renamed) {
      focusFilterIfFocusLost(filter);
    }
    return renamed;
  };

  const handleChangeStatus = async (id: number, status: ItemStatus) => {
    const changed = await list.changeStatus(id, status);
    // 상태가 바뀌어 지금 보기에서 빠진 줄에 초점이 있었으면 상태 버튼으로 옮긴다.
    if (changed) {
      focusFilterIfFocusLost(filter);
    }
  };

  const handleRetry = () => {
    reload();
    focusFilterIfFocusLost(filter);
  };

  const filterOptions = STATUS_FILTERS.map((value) => ({
    value,
    label: FILTER_LABELS[value],
    count: load.phase === 'ready' ? list.counts[value] : null,
  }));

  let content;
  if (load.phase === 'loading') {
    content = <ListSkeleton />;
  } else if (load.phase === 'failed') {
    content = <ListLoadFailed onRetry={handleRetry} />;
  } else if (list.items.length === 0) {
    content = <EmptyList />;
  } else if (list.nothingFound) {
    content = <NothingFound />;
  } else if (list.visibleItems.length === 0) {
    content = <EmptyFilter />;
  } else {
    content = (
      <ul className="rows" role="list" aria-label="등록한 상품">
        {list.visibleItems.map((item) => (
          <ItemRow
            key={item.id}
            item={item}
            now={now}
            saving={list.savingIds.has(item.id)}
            error={list.rowErrors[item.id]}
            onOpen={onOpenItem}
            onRename={handleRename}
            onChangeStatus={handleChangeStatus}
            onSetTracking={list.setTracking}
            onDismissError={list.clearRowError}
          />
        ))}
      </ul>
    );
  }

  return (
    <PageShell
      topRight={<Counters tracked={list.tracked} collector={collector} />}
      band={<RegisterForm registration={registration} />}
    >
      <div className="list-tools">
        <TextFilters
          label="상태"
          idPrefix={FILTER_ID_PREFIX}
          options={filterOptions}
          value={filter}
          onChange={list.setFilter}
        />
        <ListTools find={list.find} sort={list.sort} onFind={list.setFind} onSort={list.setSort} />
      </div>
      {content}
      <LiveNotice notice={notice} />
    </PageShell>
  );
}
