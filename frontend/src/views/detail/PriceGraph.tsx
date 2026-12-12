import { useMemo } from 'react';
import {
  buildPriceChart,
  calendarDay,
  dailyPrices,
  dayNumber,
  type ChartPeriod,
  type PriceChart,
} from '../../models/priceChart';
import type { PriceRecord } from '../../models/types';
import { formatAmount, formatLongDate, formatMonthDay } from '../common/format';
import { useNarrowScreen } from '../common/screenSize';
import { useElementWidth } from '../common/useElementWidth';

interface Props {
  /** 가격 기록 전체. 오래된 것이 앞에 온다. */
  history: PriceRecord[];
  period: ChartPeriod;
  /** 오늘이 며칠인지 정하는 현재 시각(ms). */
  now: number;
}

/** 그래프를 그릴 수 있는 가장 좁은 너비. 이보다 좁게 재지면 이 너비로 그린다. */
const MIN_WIDTH = 240;
/** 세로축 값의 글자 밑선을 눈금 선에서 내리는 거리. 글자의 가운데가 선에 온다. */
const TICK_LABEL_DROP = 4;
/** 마지막 기록의 끝에 찍는 점의 반지름. */
const END_RADIUS = 5;

function longDate(day: number): string {
  const date = calendarDay(day);
  return formatLongDate(date.year, date.month, date.day);
}

/** 그래프는 그림이므로 화면 읽기 프로그램에는 기간, 최저가, 최고가, 현재가를 한 문장으로 알린다. */
function describe({ summary }: PriceChart): string {
  return (
    `가격 그래프. ${longDate(summary.firstDay)}부터 ${longDate(summary.lastDay)}까지 ` +
    `최저 ${formatAmount(summary.lowest)}원, 최고 ${formatAmount(summary.highest)}원, ` +
    `현재 ${formatAmount(summary.current)}원.`
  );
}

/**
 * 가격 그래프 (docs/screens.md 3.1): 검은 계단 선 하나. 수집하지 못한 날은 비워 둔다.
 * 놓인 자리의 너비를 재서 그 너비대로 그리므로 글자 크기는 화면이 좁아도 그대로다.
 * 높이와 여백은 화면 너비 600px에서 바뀐다. 불러오는 중의 회색 표시와 같은 기준이다.
 */
export function PriceGraph({ history, period, now }: Props) {
  const [ref, measured] = useElementWidth<HTMLDivElement>();
  const width = measured === null ? null : Math.max(measured, MIN_WIDTH);
  const compact = useNarrowScreen();
  const today = dayNumber(now);
  const chart = useMemo(
    () => (width === null ? null : buildPriceChart(history, period, today, { width, compact })),
    [history, period, today, width, compact],
  );
  const hasRecords = useMemo(() => dailyPrices(history).length > 0, [history]);

  let content = null;
  if (width !== null && chart === null) {
    // 기록은 있는데 고른 기간에만 없는 것은 따로 알린다. 추적을 꺼 둔 지 오래된 상품이 그렇다.
    content = (
      <p className="quiet">
        {hasRecords ? '이 기간의 가격 기록이 없습니다' : '가격 기록이 없습니다'}
      </p>
    );
  } else if (chart !== null) {
    content = (
      <svg
        className="chart__svg"
        viewBox={`0 0 ${chart.width} ${chart.height}`}
        role="img"
        aria-label={describe(chart)}
      >
        <g className="chart__grid">
          {chart.yTicks.map((tick) => (
            <line key={tick.price} x1={chart.left} x2={chart.right} y1={tick.y} y2={tick.y} />
          ))}
        </g>
        <g className="chart__label chart__label--end">
          {chart.yTicks.map((tick) => (
            <text key={tick.price} x={chart.yLabelX} y={tick.y + TICK_LABEL_DROP}>
              {formatAmount(tick.price)}
            </text>
          ))}
        </g>
        <g className="chart__label">
          {chart.xLabels.map((label) => {
            const date = calendarDay(label.day);
            return (
              <text
                key={label.day}
                className={`chart__label--${label.anchor}`}
                x={label.x}
                y={chart.xLabelY}
              >
                {formatMonthDay(date.month, date.day)}
              </text>
            );
          })}
        </g>
        <path className="chart__line" d={chart.path} />
        <circle className="chart__end" cx={chart.end.x} cy={chart.end.y} r={END_RADIUS} />
        {chart.lowest !== null && (
          <text
            className={`chart__lowest chart__label--${chart.lowest.anchor}`}
            x={chart.lowest.x}
            y={chart.lowest.y}
          >
            최저 {formatAmount(chart.lowest.price)}
          </text>
        )}
      </svg>
    );
  }

  return (
    <div ref={ref} className="chart">
      {content}
    </div>
  );
}
