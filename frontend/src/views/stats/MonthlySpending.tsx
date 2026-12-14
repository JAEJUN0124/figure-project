import type { SpendingByYear } from '../../controllers/useStatsScreen';
import { buildSpendingChart, hasSpending, spendingRows } from '../../models/spendingChart';
import type { YearSpending } from '../../models/types';
import { formatAmount, formatSpendingSummary } from '../common/format';
import { TextFilters } from '../common/TextFilters';
import { useElementWidth } from '../common/useElementWidth';

interface Props {
  spending: SpendingByYear;
  /** 아직 값을 모른다. 그동안은 그래프 자리에 회색 표시를 둔다. */
  loading: boolean;
}

const TITLE_ID = 'monthly-spending-title';

/** 세로 막대의 모서리 반지름과, 달마다 한 줄씩 적을 때의 가로 막대 굵기. */
const BAR_RADIUS = 3;
const ROW_BAR_HEIGHT = 8;

/** 열두 달의 세로 막대. 가장 많이 쓴 달만 검정이고, 금액은 막대 위에 적는다. */
function BarChart({ entry, width }: { entry: YearSpending; width: number }) {
  const chart = buildSpendingChart(entry.months, width);
  return (
    <svg
      className="spending__svg"
      viewBox={`0 0 ${chart.width} ${chart.height}`}
      role="img"
      aria-label={formatSpendingSummary(entry.year, entry.months)}
    >
      <line
        className="spending__baseline"
        x1={0}
        x2={chart.width}
        y1={chart.baselineY}
        y2={chart.baselineY}
      />
      {chart.months.map((month) => (
        <g key={month.month}>
          <text
            className={month.bar === null ? 'spending__month' : 'spending__month is-spent'}
            x={month.centerX}
            y={chart.monthLabelY}
          >
            {month.month}월
          </text>
          {month.bar !== null && (
            <rect
              className={month.largest ? 'spending__bar is-largest' : 'spending__bar'}
              x={month.bar.x}
              y={month.bar.y}
              width={month.bar.width}
              height={month.bar.height}
              rx={BAR_RADIUS}
            />
          )}
          {month.amountY !== null && (
            <text className="spending__amount" x={month.centerX} y={month.amountY}>
              {formatAmount(month.amount)}
            </text>
          )}
        </g>
      ))}
    </svg>
  );
}

/** 좁은 화면에서 쓴다. 결제가 있는 달마다 한 줄: 달, 얇은 가로 막대, 금액. 최근 달이 위에 온다. */
function MonthRows({ entry }: { entry: YearSpending }) {
  return (
    <ul className="month-rows" role="list" aria-label={`${entry.year}년 월별 구매금액`}>
      {spendingRows(entry.months).map((row) => (
        <li key={row.month} className="month-row">
          <span>{row.month}월</span>
          {/* 길이를 백분율로 준다. viewBox가 없어 모서리 반지름은 화면의 픽셀 그대로다. */}
          <svg
            className="month-row__bar"
            width="100%"
            height={ROW_BAR_HEIGHT}
            aria-hidden="true"
            focusable="false"
          >
            <rect
              className="month-row__track"
              width="100%"
              height={ROW_BAR_HEIGHT}
              rx={ROW_BAR_HEIGHT / 2}
            />
            <rect
              className={row.largest ? 'month-row__fill is-largest' : 'month-row__fill'}
              width={`${row.share}%`}
              height={ROW_BAR_HEIGHT}
              rx={ROW_BAR_HEIGHT / 2}
            />
          </svg>
          <span className="month-row__amount">{formatAmount(row.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

/**
 * 월별 지출 구역 (docs/screens.md 4.2): 연도 고르기, 그 해에 낸 돈과 결제 건수, 월별 막대.
 * 열두 달의 세로 막대와 달마다 한 줄씩 적은 것을 함께 만들어 두고, 화면 너비에 따라
 * 스타일이 한쪽만 보여 준다 (600px보다 좁으면 한 줄씩).
 */
export function MonthlySpending({ spending, loading }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const { years, selected } = spending;

  let content = null;
  if (loading) {
    content = <span className="spending__skeleton" aria-hidden="true" />;
  } else if (selected === null) {
    content = <p className="quiet">구매 기록이 없습니다</p>;
  } else if (hasSpending(selected.months)) {
    content = (
      <>
        <div className="spending__bars">
          {/* 자리의 너비를 잰 뒤에 그 너비대로 그린다. */}
          {width !== null && width > 0 && <BarChart entry={selected} width={width} />}
        </div>
        <div className="spending__rows">
          <MonthRows entry={selected} />
        </div>
      </>
    );
  }

  const title = (
    <h2 id={TITLE_ID} className="stats-section__title">
      월별 지출
    </h2>
  );

  return (
    <section className="stats-section stats-section--spending" aria-labelledby={TITLE_ID}>
      {years !== null && selected !== null ? (
        // 넓은 화면에서는 제목 아래 줄에 연도와 그 해의 합계를 양끝으로 놓고,
        // 좁은 화면에서는 제목 옆에 합계를, 그 아래에 연도를 놓는다.
        <div className="spending__head">
          {title}
          <div className="spending__years">
            <TextFilters
              label="연도"
              idPrefix="spending-year"
              options={years.map((year) => ({ value: String(year), label: String(year) }))}
              value={String(selected.year)}
              onChange={(value) => spending.selectYear(Number(value))}
            />
          </div>
          <p className="spending__total">
            <span className="spending__total-amount">{formatAmount(selected.amount)}</span>원 ·{' '}
            {formatAmount(selected.count)}건
          </p>
        </div>
      ) : (
        title
      )}
      {/* 0원으로 적은 결제뿐인 해는 위의 합계(`0원 · 1건`)만 보여 준다. 빈 가로선과 빈 목록은 그리지 않는다. */}
      <div ref={ref} className="spending__chart" hidden={content === null}>
        {content}
      </div>
    </section>
  );
}
