import { STATUS_LABELS } from '../../models/labels';
import type { Stats } from '../../models/types';
import { formatAmount } from '../common/format';

interface Props {
  /** 아직 모르면 null. */
  owned: Stats['owned'] | null;
  /** 불러오는 중이면 숫자 자리에 회색 표시를 둔다. */
  loading: boolean;
}

const LABEL_ID = 'owned-total-label';

/**
 * 상단 띠의 `산 것`: 예약과 보유 상품의 결제 기록을 모두 더한 값. `살 것`과 같은 크기로 오른쪽에 놓는다.
 * 그 아래에 보유 상품의 수량과 올해 낸 돈을 적는다. 좁은 화면에서는 `살 것`의 내역 칸으로 들어간다.
 */
export function OwnedTotal({ owned, loading }: Props) {
  let amount;
  if (owned !== null) {
    amount = (
      <p className="hero__amount">
        {formatAmount(owned.amount)}
        <span className="hero__unit">원</span>
      </p>
    );
  } else if (loading) {
    amount = <span className="hero__skeleton" aria-hidden="true" />;
  } else {
    amount = <p className="hero__amount hero__amount--unknown">–</p>;
  }

  return (
    <section className="hero hero--owned" aria-labelledby={LABEL_ID}>
      <h2 id={LABEL_ID} className="hero__label">
        산 것
      </h2>
      <div className="hero__figure">{amount}</div>
      {owned !== null && (
        <dl className="hero__parts">
          <div className="hero__part">
            <dt>{STATUS_LABELS.owned}</dt>
            <dd>{owned.count}개</dd>
          </div>
          <div className="hero__part">
            <dt>올해</dt>
            <dd>{formatAmount(owned.this_year_amount)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
