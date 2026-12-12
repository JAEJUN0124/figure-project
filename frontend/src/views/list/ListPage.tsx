import { STATUS_FILTERS, type StatusFilter } from '../../controllers/useItemList';
import { useListScreen } from '../../controllers/useListScreen';
import { STATUS_LABELS } from '../../models/labels';
import type { ItemStatus } from '../../models/types';
import { PageShell } from '../common/PageShell';
import { TextFilters, textFilterId } from '../common/TextFilters';
import { Counters } from './Counters';
import { ItemRow } from './ItemRow';
import { EmptyFilter, EmptyList, ListLoadFailed, ListSkeleton } from './ListStates';
import { RegisterForm } from './RegisterForm';

const FILTER_ID_PREFIX = 'status-filter';
const FILTER_LABELS: Record<StatusFilter, string> = { all: '전체', ...STATUS_LABELS };

/** 초점을 가진 요소가 화면에서 사라졌으면 고른 상태 버튼으로 초점을 옮긴다. */
function focusFilterIfFocusLost(filter: StatusFilter) {
  requestAnimationFrame(() => {
    const active = document.activeElement;
    if (active === null || active === document.body) {
      document.getElementById(textFilterId(FILTER_ID_PREFIX, filter))?.focus();
    }
  });
}

interface Props {
  /** 목록이 지금 보이는 화면인지. 다른 화면을 보는 동안에도 목록은 남아 있다. */
  shown: boolean;
  /** 상품명을 눌렀을 때 상세 화면으로 옮긴다. */
  onOpenItem: (itemId: number) => void;
}

/** 목록 화면 (docs/screens.md 2장): 등록 영역, 상태 고르기, 상품 목록. */
export function ListPage({ shown, onOpenItem }: Props) {
  const { collector, registration, list, notice, now, reload } = useListScreen({ shown });
  const { load, filter } = list;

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
            onRename={list.rename}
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
      <TextFilters
        label="상태"
        idPrefix={FILTER_ID_PREFIX}
        options={filterOptions}
        value={filter}
        onChange={list.setFilter}
      />
      {content}
      <p className="visually-hidden" role="status" aria-live="polite">
        {notice}
      </p>
    </PageShell>
  );
}
