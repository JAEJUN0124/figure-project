import { STATUS_LABELS } from '../../models/labels';
import type { Stats } from '../../models/types';
import { formatAmount } from '../common/format';
import { PriceChange } from '../common/PriceChange';

interface Props {
  /** 아직 모르면 null. */
  stats: Stats | null;
  /** 불러오는 중이면 숫자 자리에 회색 표시를 둔다. */
  loading: boolean;
}

const LABEL_ID = 'wanted-total-label';

/**
 * 상단 띠의 `살 것`: 위시리스트와 예약 상품의 현재가에 수량을 곱해 더한 값과 상태별 내역.
 * 예약 상품은 이미 낸 돈을 뺀 남은 금액이다. 개수와 금액은 서버가 셈한 값을 그대로 적는다.
 * 품절인 상품도 마지막으로 수집한 가격으로 들어간다. 합계 옆에는 등록 때 대비 변동을 적는다.
 * 좁은 화면에서는 큰 숫자를 이것 하나만 두므로, `산 것`을 내역의 셋째 칸으로 함께 적는다.
 */
export function WantedTotal({ stats, loading }: Props) {
  let amount;
  if (stats !== null) {
    amount = (
      <p className="hero__amount">
        {formatAmount(stats.wanted.amount)}
        <span className="hero__unit">원</span>
      </p>
    );
  } else if (loading) {
    amount = <span className="hero__skeleton" aria-hidden="true" />;
  } else {
    amount = <p className="hero__amount hero__amount--unknown">–</p>;
  }

  return (
    <section className="hero" aria-labelledby={LABEL_ID}>
      <h2 id={LABEL_ID} className="hero__label">
        살 것
      </h2>
      <div className="hero__figure">
        {amount}
        {stats !== null && stats.wanted.change !== 0 && (
          <p className="hero__change">
            <span className="hero__change-label">등록 때보다</span>
            <PriceChange change={stats.wanted.change} />
          </p>
        )}
      </div>
      {stats !== null && (
        <dl className="hero__parts">
          <div className="hero__part">
            <dt>
              {STATUS_LABELS.wishlist} {stats.wanted.wishlist.count}개
            </dt>
            <dd>{formatAmount(stats.wanted.wishlist.amount)}</dd>
          </div>
          <div className="hero__part">
            <dt>
              {STATUS_LABELS.reserved} {stats.wanted.reserved.count}개
            </dt>
            <dd>{formatAmount(stats.wanted.reserved.amount)}</dd>
          </div>
          {/* 좁은 화면에서만 보인다. 넓은 화면에서는 옆에 놓인 `산 것`이 같은 값을 크게 보여 준다. */}
          <div className="hero__part hero__part--owned">
            <dt>산 것 {stats.owned.count}개</dt>
            <dd>{formatAmount(stats.owned.amount)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
