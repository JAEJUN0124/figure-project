import type { PriceChangeList } from '../../controllers/useStatsScreen';
import { STATUS_LABELS } from '../../models/labels';
import { CHANGE_FILTERS, priceChange, type ChangeFilter } from '../../models/priceChange';
import type { Item } from '../../models/types';
import { FetchedTime } from '../common/FetchedTime';
import { ItemLink } from '../common/ItemLink';
import { Price } from '../common/Price';
import { PriceChange } from '../common/PriceChange';
import { TextFilters } from '../common/TextFilters';
import { Thumbnail } from '../common/Thumbnail';

interface Props {
  changes: PriceChangeList;
  /** 아직 값을 모른다. 그동안은 줄 자리에 회색 표시를 둔다. */
  loading: boolean;
  /** 상대 시각 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 상품명을 눌렀을 때 상세 화면으로 옮긴다. */
  onOpenItem: (itemId: number, link: HTMLElement) => void;
}

const TITLE_ID = 'price-changes-title';

const FILTER_LABELS: Record<ChangeFilter, string> = {
  all: '전체',
  down: '내림',
  up: '오름',
  soldout: '품절',
};

const SKELETON_ROWS = [0, 1];

function ChangeRow({
  item,
  now,
  onOpenItem,
}: {
  item: Item;
  now: number;
  onOpenItem: (itemId: number, link: HTMLElement) => void;
}) {
  const soldOut = item.sold_out === true;
  const change = priceChange(item);
  const changed = change !== null && change !== 0;

  return (
    <li className="change-row">
      <Thumbnail url={item.image_url} size={48} />
      <div className="change-row__text">
        <ItemLink
          className="change-row__name"
          itemId={item.id}
          title={item.name}
          onOpen={onOpenItem}
        >
          {item.name}
        </ItemLink>
        <p className="change-row__sub">
          <span>{STATUS_LABELS[item.status]}</span>
          <span>
            <FetchedTime iso={item.last_fetched_at} now={now} fallback="수집 기록 없음" spoken />
          </span>
        </p>
      </div>
      <div className="change-row__figures">
        <Price price={item.price} soldOut={soldOut} />
        {(soldOut || changed) && (
          <p className="change-row__delta">
            {/* 좁은 화면에서는 품절을 가격 앞이 아니라 이 줄에 굵게 적는다. 둘 중 하나만 보인다. */}
            {soldOut && <span className="change-row__soldout">품절</span>}
            <PriceChange change={change} />
          </p>
        )}
      </div>
    </li>
  );
}

/**
 * 가격 변동 구역 (docs/screens.md 4.2): 위시리스트와 예약 상품 가운데 가격이 등록 때와 다르거나
 * 품절인 것을, 고른 것(전체·내림·오름·품절)에 해당하는 것만 보여 준다.
 */
export function PriceChanges({ changes, loading, now, onOpenItem }: Props) {
  const filterOptions = CHANGE_FILTERS.map((value) => ({
    value,
    label: FILTER_LABELS[value],
    count: changes.counts === null ? null : changes.counts[value],
  }));

  let content;
  if (loading) {
    content = (
      <div className="change-rows" aria-hidden="true">
        {SKELETON_ROWS.map((row) => (
          <div key={row} className="skeleton-row">
            <span className="thumb" />
            <span className="skeleton-row__lines">
              <span className="skeleton-bar skeleton-bar--name" />
              <span className="skeleton-bar skeleton-bar--sub" />
            </span>
            <span className="skeleton-bar skeleton-bar--price" />
          </div>
        ))}
      </div>
    );
  } else if (changes.empty) {
    content = <p className="quiet">가격이 바뀐 상품이 없습니다</p>;
  } else if (changes.items.length === 0) {
    content = <p className="quiet">해당하는 상품이 없습니다</p>;
  } else {
    content = (
      <ul className="change-rows" role="list" aria-labelledby={TITLE_ID}>
        {changes.items.map((item) => (
          <ChangeRow key={item.id} item={item} now={now} onOpenItem={onOpenItem} />
        ))}
      </ul>
    );
  }

  return (
    <section className="stats-section stats-section--changes" aria-labelledby={TITLE_ID}>
      <div className="stats-section__head">
        <h2 id={TITLE_ID} className="stats-section__title">
          가격 변동
        </h2>
        <p className="stats-section__note">등록 때와 비교</p>
      </div>
      <TextFilters
        label="변동"
        idPrefix="change-filter"
        options={filterOptions}
        value={changes.filter}
        onChange={changes.setFilter}
      />
      {content}
    </section>
  );
}
