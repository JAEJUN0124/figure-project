import { formatAmount } from './format';

interface Props {
  /** 마지막으로 수집한 판매가. 모르면 null. */
  price: number | null;
  soldOut: boolean;
  /** 품절이 풀렸다. 가격 앞에 초록 `재입고`를 붙인다. 통계 화면의 가격 변동 구역에서만 쓴다. */
  restock?: boolean;
}

/**
 * 현재가. 품절이면 가격을 회색으로 바꾸고 앞에 빨간 `품절`을 붙인다.
 * 재입고이면 같은 자리에 초록 `재입고`를 붙인다.
 */
export function Price({ price, soldOut, restock = false }: Props) {
  if (price === null) {
    return (
      <p className="price price--none">
        <span aria-hidden="true">—</span>
        <span className="visually-hidden">가격 없음</span>
      </p>
    );
  }
  return (
    <p className={soldOut ? 'price price--soldout' : 'price'}>
      {soldOut && <span className="price__soldout">품절</span>}
      {restock && !soldOut && <span className="price__restock">재입고</span>}
      {formatAmount(price)}
      <span className="price__unit">원</span>
    </p>
  );
}
