import { DATA_STATUS_LABELS, STATUS_OPTIONS } from '../../models/labels';
import { priceChange } from '../../models/priceChange';
import type { Item, ItemStatus } from '../../models/types';
import { FetchedTime } from '../common/FetchedTime';
import { formatAmount } from '../common/format';
import { ItemLink } from '../common/ItemLink';
import { ItemName } from '../common/ItemName';
import { Price } from '../common/Price';
import { PriceChange } from '../common/PriceChange';
import { SelectMenu } from '../common/SelectMenu';
import { Thumbnail } from '../common/Thumbnail';
import { TrackingSwitch } from '../common/TrackingSwitch';

interface Props {
  item: Item;
  /** 상대 시각 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 서버 응답을 기다리는 중. */
  saving: boolean;
  /** 이 줄 아래에 보여 줄 실패 이유. */
  error: string | undefined;
  /** 상품명을 눌렀을 때 상세 화면으로 옮긴다. */
  onOpen: (id: number, link: HTMLElement) => void;
  onRename: (id: number, name: string) => Promise<boolean>;
  onChangeStatus: (id: number, status: ItemStatus) => void;
  onSetTracking: (id: number, tracking: boolean) => void;
  onDismissError: (id: number) => void;
}

/** 상품 한 줄: 이미지, 이름, 수집 시각과 데이터 상태·최저가·수량, 상태, 추적, 현재가와 변동. */
export function ItemRow({
  item,
  now,
  saving,
  error,
  onOpen,
  onRename,
  onChangeStatus,
  onSetTracking,
  onDismissError,
}: Props) {
  const nameId = `item-${item.id}-name`;
  const dataAlert = DATA_STATUS_LABELS[item.data_status];
  const change = priceChange(item);

  return (
    <li className={saving ? 'row is-saving' : 'row'} aria-busy={saving}>
      <Thumbnail url={item.image_url} />
      <div className="row__text">
        <ItemName
          name={item.name}
          shopUrl={item.shop_url}
          nameId={nameId}
          saving={saving}
          onRename={(name) => onRename(item.id, name)}
          onDismissError={() => onDismissError(item.id)}
        >
          <ItemLink
            id={nameId}
            className="name__text"
            itemId={item.id}
            title={item.name}
            onOpen={onOpen}
          >
            {item.name}
          </ItemLink>
        </ItemName>
        <p className="row__sub">
          <span>
            <FetchedTime iso={item.last_fetched_at} now={now} fallback="수집 기록 없음" spoken />
          </span>
          {dataAlert !== null && <span className="row__alert">{dataAlert}</span>}
          {item.lowest_price !== null && (
            <span className="row__lowest">최저 {formatAmount(item.lowest_price)}</span>
          )}
          {/* 1개일 때는 적지 않는다. 현재가는 한 개의 값 그대로다. */}
          {item.quantity >= 2 && <span className="row__quantity">{item.quantity}개</span>}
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
        <Price price={item.price} soldOut={item.sold_out === true} />
        {change !== null && change !== 0 && (
          <p className="row__change">
            <PriceChange change={change} />
          </p>
        )}
      </div>
      {error !== undefined && (
        <p className="row__error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}
