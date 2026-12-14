import type { Ref } from 'react';
import { DATA_STATUS_LABELS } from '../../models/labels';
import { priceChange } from '../../models/priceChange';
import type { Item } from '../../models/types';
import { FetchedTime } from '../common/FetchedTime';
import { formatAmount } from '../common/format';
import { ItemName } from '../common/ItemName';
import { PriceChange } from '../common/PriceChange';
import { Thumbnail } from '../common/Thumbnail';

interface Props {
  item: Item;
  /** 결제 기록이 하나라도 있는지. 있으면 낸 돈의 합을 적는다. */
  hasPurchases: boolean;
  /** 상품명 요소의 id. 본문의 상태 메뉴가 대상을 가리킬 때 쓴다. */
  nameId: string;
  /** 상품명 제목. 다른 화면에서 옮겨 왔을 때 초점을 여기로 옮긴다. */
  nameRef: Ref<HTMLHeadingElement>;
  /** 상대 시각 계산에 쓰는 현재 시각(ms). */
  now: number;
  /** 서버 응답을 기다리는 중. */
  saving: boolean;
  /** 이름을 고치다 실패한 이유. 상품명 아래에 보여 준다. */
  error: string | null;
  onRename: (name: string) => Promise<boolean>;
  onDismissError: () => void;
}

/** 큰 글자의 현재가. 품절이면 앞에 빨간 `품절`을 붙이고 가격을 회색으로 적는다. */
function CurrentPrice({ item }: { item: Item }) {
  if (item.price === null) {
    return (
      <p className="detail__price detail__price--none">
        <span aria-hidden="true">—</span>
        <span className="visually-hidden">가격 없음</span>
      </p>
    );
  }
  const soldOut = item.sold_out === true;
  return (
    <p className={soldOut ? 'detail__price detail__price--soldout' : 'detail__price'}>
      {soldOut && <span className="detail__soldout">품절</span>}
      {formatAmount(item.price)}
      <span className="detail__unit">원</span>
    </p>
  );
}

/**
 * 상세 화면의 상단 띠: 상품 이미지, 상품명과 이름 수정·샵 링크, 현재가와 등록 때 대비 변동,
 * 그 아래에 등록 때의 가격, 최저가, 낸 돈의 합(`결제 130,000`), 수량(`2개`), 마지막 수집 시각.
 */
export function DetailBand({
  item,
  hasPurchases,
  nameId,
  nameRef,
  now,
  saving,
  error,
  onRename,
  onDismissError,
}: Props) {
  const dataAlert = DATA_STATUS_LABELS[item.data_status];
  // 결제 기록은 상태가 예약이나 보유일 때만 보이고 고칠 수 있다. 위시리스트로 옮긴 상품의 기록은
  // 남아 있어도 화면에서 가리므로 낸 돈도 적지 않는다.
  const paidAmount = hasPurchases && item.status !== 'wishlist' ? item.paid_amount : null;

  return (
    <section
      className={saving ? 'detail is-saving' : 'detail'}
      aria-labelledby={nameId}
      aria-busy={saving}
    >
      <Thumbnail url={item.image_url} size={128} />
      <div className="detail__text">
        <ItemName
          name={item.name}
          shopUrl={item.shop_url}
          nameId={nameId}
          saving={saving}
          onRename={onRename}
          onDismissError={onDismissError}
        >
          {/* 눌러서 닿는 요소는 아니고, 화면을 옮겨 왔을 때만 초점을 받는다. */}
          <h2 ref={nameRef} id={nameId} className="name__text" tabIndex={-1}>
            {item.name}
          </h2>
        </ItemName>
        {error !== null && (
          <p className="detail__error" role="alert">
            {error}
          </p>
        )}
        <div className="detail__figure">
          <CurrentPrice item={item} />
          <PriceChange change={priceChange(item)} />
        </div>
        <dl className="detail__facts">
          {item.first_price !== null && (
            <div className="detail__fact">
              <dt>등록 때</dt>
              <dd>{formatAmount(item.first_price)}</dd>
            </div>
          )}
          {item.lowest_price !== null && (
            <div className="detail__fact">
              <dt>최저</dt>
              <dd>{formatAmount(item.lowest_price)}</dd>
            </div>
          )}
          {paidAmount !== null && (
            <div className="detail__fact">
              <dt>결제</dt>
              <dd>{formatAmount(paidAmount)}</dd>
            </div>
          )}
          {/* 1개일 때는 적지 않는다. 이름표는 화면 읽기 프로그램에만 읽힌다. */}
          {item.quantity >= 2 && (
            <div className="detail__fact">
              <dt className="visually-hidden">수량</dt>
              <dd>{item.quantity}개</dd>
            </div>
          )}
          <div className="detail__fact">
            <dt>수집</dt>
            <dd>
              <FetchedTime iso={item.last_fetched_at} now={now} fallback="없음" />
            </dd>
            {dataAlert !== null && <dd className="detail__alert">{dataAlert}</dd>}
          </div>
        </dl>
      </div>
    </section>
  );
}

/** 불러오는 동안 상단 띠의 이미지, 이름, 가격 자리를 채우는 회색 표시. */
export function DetailBandSkeleton() {
  return (
    <div className="detail" aria-hidden="true">
      <span className="thumb" />
      <div className="detail__text">
        <span className="detail__skeleton detail__skeleton--name" />
        <span className="detail__skeleton detail__skeleton--price" />
        <span className="detail__skeleton detail__skeleton--facts" />
      </div>
    </div>
  );
}
