import { STATUS_OPTIONS } from '../../models/labels';
import type { Item, ItemStatus } from '../../models/types';
import { formatAmount, formatExactTime, formatRelativeTime } from '../common/format';
import { SelectMenu } from '../common/SelectMenu';
import { Thumbnail } from '../common/Thumbnail';
import { TrackingSwitch } from '../common/TrackingSwitch';
import { ItemName } from './ItemName';

interface Props {
  item: Item;
  /** 상대 시각 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 서버 응답을 기다리는 중. */
  saving: boolean;
  /** 이 줄 아래에 보여 줄 실패 이유. */
  error: string | undefined;
  onRename: (id: number, name: string) => Promise<boolean>;
  onChangeStatus: (id: number, status: ItemStatus) => void;
  onSetTracking: (id: number, tracking: boolean) => void;
  onDismissError: (id: number) => void;
}

function Price({ item }: { item: Item }) {
  if (item.price === null) {
    return (
      <p className="price price--none">
        <span aria-hidden="true">—</span>
        <span className="visually-hidden">가격 없음</span>
      </p>
    );
  }
  const soldOut = item.sold_out === true;
  return (
    <p className={soldOut ? 'price price--soldout' : 'price'}>
      {soldOut && <span className="price__soldout">품절</span>}
      {formatAmount(item.price)}
      <span className="price__unit">원</span>
    </p>
  );
}

/** 마지막으로 수집에 성공한 시각. 마우스를 올리면 정확한 시각이 뜬다. */
function FetchedTime({ iso, now }: { iso: string | null; now: number }) {
  const relative = iso === null ? null : formatRelativeTime(iso, now);
  if (iso === null || relative === null) {
    return <>수집 기록 없음</>;
  }
  return (
    <time dateTime={iso} title={formatExactTime(iso) ?? undefined}>
      <span className="visually-hidden">마지막 수집 </span>
      {relative}
    </time>
  );
}

/** 상품 한 줄: 이미지, 이름, 수집 시각, 상태, 추적, 현재가. */
export function ItemRow({
  item,
  now,
  saving,
  error,
  onRename,
  onChangeStatus,
  onSetTracking,
  onDismissError,
}: Props) {
  const nameId = `item-${item.id}-name`;

  return (
    <li className={saving ? 'row is-saving' : 'row'} aria-busy={saving}>
      <Thumbnail url={item.image_url} />
      <div className="row__text">
        <ItemName
          item={item}
          nameId={nameId}
          saving={saving}
          onRename={(name) => onRename(item.id, name)}
          onDismissError={() => onDismissError(item.id)}
        />
        <p className="row__sub">
          <FetchedTime iso={item.last_fetched_at} now={now} />
        </p>
      </div>
      <SelectMenu
        className="row__status"
        label="상태"
        options={STATUS_OPTIONS}
        value={item.status}
        describedBy={nameId}
        onChange={(status) => onChangeStatus(item.id, status)}
      />
      <TrackingSwitch
        checked={item.tracking}
        label={`${item.name} 가격 추적`}
        onChange={(tracking) => onSetTracking(item.id, tracking)}
      />
      <div className="row__price">
        <Price item={item} />
      </div>
      {error !== undefined && (
        <p className="row__error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}
