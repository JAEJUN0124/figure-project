import { describe, expect, it } from 'vitest';
import {
  buildPriceChart,
  calendarDay,
  dailyPrices,
  dayNumber,
  periodRange,
  priceScale,
} from './priceChart';
import type { PriceRecord } from './types';

/** PC의 현지 시각으로 만든 시각. 시험이 시간대에 매이지 않게 한다. `month`는 1~12다. */
function local(month: number, day: number, hour = 4, minute = 0): Date {
  return new Date(2026, month - 1, day, hour, minute);
}

function record(month: number, day: number, price: number, hour = 4): PriceRecord {
  return { fetched_at: local(month, day, hour).toISOString(), price, sold_out: false };
}

function dayOf(month: number, day: number): number {
  return dayNumber(local(month, day).getTime());
}

/** 첫 날부터 마지막 날까지 하루에 하나씩, 같은 가격의 기록. */
function run(from: [number, number], to: [number, number], price: number): PriceRecord[] {
  const records: PriceRecord[] = [];
  const end = local(to[0], to[1]).getTime();
  for (let date = local(from[0], from[1]); date.getTime() <= end; ) {
    records.push({ fetched_at: date.toISOString(), price, sold_out: false });
    date = new Date(date.getFullYear(), date.getMonth(), date.getDate() + 1, 4);
  }
  return records;
}

/**
 * 목업 보드 3의 기록: 10월 2일 308,000원으로 시작해 10월 20일에 298,000원으로 내렸다가
 * 10월 28일에 돌아오고, 11월 5일부터 8일까지는 기록이 없고, 11월 18일부터 320,000원.
 */
const MOCKUP: PriceRecord[] = [
  ...run([10, 2], [10, 19], 308000),
  ...run([10, 20], [10, 27], 298000),
  ...run([10, 28], [11, 4], 308000),
  ...run([11, 9], [11, 17], 308000),
  ...run([11, 18], [12, 1], 320000),
];
const TODAY = dayOf(12, 1);

/** 넓은 화면에서 본문 너비(960px)만큼의 자리. */
const WIDE = { width: 960, compact: false };
/** 화면 너비 375px에서의 자리. */
const NARROW = { width: 335, compact: true };

describe('dayNumber', () => {
  it('같은 날의 시각은 같은 번호다', () => {
    expect(dayNumber(local(10, 2, 0, 0).getTime())).toBe(dayNumber(local(10, 2, 23, 59).getTime()));
  });

  it('두 날짜의 차가 날 수다', () => {
    expect(dayOf(12, 1) - dayOf(10, 2)).toBe(60);
    expect(dayOf(10, 3) - dayOf(10, 2)).toBe(1);
  });

  it('번호를 연월일로 되돌린다', () => {
    expect(calendarDay(dayOf(10, 2))).toEqual({ year: 2026, month: 10, day: 2 });
    expect(calendarDay(dayOf(12, 31) + 1)).toEqual({ year: 2027, month: 1, day: 1 });
  });
});

describe('dailyPrices', () => {
  it('날짜마다 값 하나를 날짜순으로 돌려준다', () => {
    const days = dailyPrices([record(10, 2, 308000), record(10, 3, 306000)]);
    expect(days).toEqual([
      { day: dayOf(10, 2), price: 308000 },
      { day: dayOf(10, 3), price: 306000 },
    ]);
  });

  it('같은 날에 기록이 여럿이면 마지막 값을 쓴다', () => {
    const days = dailyPrices([
      record(10, 2, 308000, 4),
      record(10, 2, 305000, 13),
      record(10, 2, 301000, 23),
      record(10, 3, 300000, 0),
    ]);
    expect(days.map((point) => point.price)).toEqual([301000, 300000]);
  });

  it('순서가 뒤섞여 와도 시각으로 가린다', () => {
    const days = dailyPrices([
      record(10, 3, 300000),
      record(10, 2, 301000, 23),
      record(10, 2, 308000, 4),
    ]);
    expect(days).toEqual([
      { day: dayOf(10, 2), price: 301000 },
      { day: dayOf(10, 3), price: 300000 },
    ]);
  });

  it('기록이 없는 날은 만들지 않고, 시각을 읽을 수 없는 기록은 뺀다', () => {
    const days = dailyPrices([
      record(10, 2, 308000),
      { fetched_at: '어제', price: 1, sold_out: false },
      record(10, 5, 300000),
    ]);
    expect(days.map((point) => point.day)).toEqual([dayOf(10, 2), dayOf(10, 5)]);
  });
});

describe('periodRange', () => {
  const days = dailyPrices(MOCKUP);

  it('1개월은 오늘까지 30일, 3개월은 90일이다', () => {
    expect(periodRange('month', days, TODAY)).toEqual({ first: TODAY - 29, last: TODAY });
    expect(periodRange('quarter', days, TODAY)).toEqual({ first: TODAY - 89, last: TODAY });
  });

  it('전체는 첫 기록의 날부터 오늘까지다', () => {
    expect(periodRange('all', days, TODAY)).toEqual({ first: dayOf(10, 2), last: TODAY });
  });

  it('기록이 없어도 1개월과 3개월은 범위가 있고, 전체는 없다', () => {
    expect(periodRange('month', [], TODAY)).toEqual({ first: TODAY - 29, last: TODAY });
    expect(periodRange('all', [], TODAY)).toBeNull();
  });

  it('기록이 오늘보다 뒤에 있으면 그 날까지 넓힌다', () => {
    const early = dayOf(11, 20);
    expect(periodRange('all', days, early)).toEqual({ first: dayOf(10, 2), last: TODAY });
  });
});

describe('priceScale', () => {
  it('만 원 단위의 눈금 셋을 만들고, 최저가 아래로는 적지 않는다', () => {
    expect(priceScale(298000, 320000)).toEqual({
      low: 290000,
      high: 320000,
      ticks: [300000, 310000, 320000],
    });
  });

  it('최고가가 눈금 사이에 있으면 그 위의 눈금까지 넓힌다', () => {
    expect(priceScale(168000, 189000)).toEqual({
      low: 160000,
      high: 190000,
      ticks: [170000, 180000, 190000],
    });
  });

  it('변동이 작으면 천 원 단위로 적는다', () => {
    expect(priceScale(32900, 34900)).toEqual({
      low: 32000,
      high: 35000,
      ticks: [33000, 34000, 35000],
    });
  });

  it('최저가가 눈금 위에 있으면 그 값도 적는다', () => {
    expect(priceScale(30000, 34900).ticks).toEqual([30000, 32000, 34000, 36000]);
  });

  it('눈금이 둘뿐이면 최저가 아래의 값도 적어 셋을 채운다', () => {
    expect(priceScale(1100, 1900)).toEqual({ low: 1000, high: 2000, ticks: [1000, 1500, 2000] });
  });

  it('값이 모두 같으면 그 값을 가운데에 두고 위아래로 한 칸씩 둔다', () => {
    expect(priceScale(320000, 320000)).toEqual({
      low: 310000,
      high: 330000,
      ticks: [310000, 320000, 330000],
    });
    expect(priceScale(32900, 32900)).toEqual({
      low: 32000,
      high: 34000,
      ticks: [32000, 33000, 34000],
    });
  });

  it('가격이 0원이어도 범위를 만든다', () => {
    const scale = priceScale(0, 0);
    expect(scale.low).toBe(0);
    expect(scale.high).toBeGreaterThan(0);
    expect(scale.ticks).toHaveLength(3);
  });

  it('어떤 범위든 눈금은 서너 개이고 값이 범위 안에 든다', () => {
    const ranges: [number, number][] = [
      [1, 2],
      [0, 10],
      [900, 1000],
      [1000, 10000],
      [9900, 10100],
      [12000, 498000],
      [79800, 89800],
      [100000, 101000],
      [248000, 399000],
      [999999, 1000001],
      [1250000, 2980000],
    ];
    for (const [min, max] of ranges) {
      const { low, high, ticks } = priceScale(min, max);
      expect(ticks.length, `${min}~${max}`).toBeGreaterThanOrEqual(3);
      expect(ticks.length, `${min}~${max}`).toBeLessThanOrEqual(4);
      expect(low, `${min}~${max}`).toBeLessThanOrEqual(min);
      expect(high, `${min}~${max}`).toBeGreaterThanOrEqual(max);
      expect(ticks[0], `${min}~${max}`).toBeGreaterThanOrEqual(low);
      expect(ticks.at(-1), `${min}~${max}`).toBe(high);
      // 눈금 사이의 간격이 모두 같다.
      const gaps = new Set(ticks.slice(1).map((tick, index) => tick - (ticks[index] ?? 0)));
      expect(gaps.size, `${min}~${max}`).toBe(1);
    }
  });
});

describe('buildPriceChart', () => {
  it('목업의 기록을 계단 선으로 만든다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, WIDE);

    expect(chart).not.toBeNull();
    expect(chart).toMatchObject({ width: 960, height: 300, left: 72, right: 950, yLabelX: 60 });
    // 하루의 너비는 878 / 61일. 10월 20일에 내리고 28일에 돌아오며,
    // 11월 4일의 끝에서 끊겼다가 9일에 다시 시작해 18일에 오른다.
    expect(chart?.path).toBe('M72 132.8H331.1V196.8H446.2V132.8H561.4M619 132.8H748.5V56H950');
  });

  it('세로축 눈금을 위아래 끝 사이에 놓는다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, WIDE);

    expect(chart?.yTicks).toEqual([
      { price: 300000, y: 184 },
      { price: 310000, y: 120 },
      { price: 320000, y: 56 },
    ]);
  });

  it('가로축에 첫 날, 가운데, 마지막 날을 적는다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, WIDE);

    expect(chart?.xLabels).toEqual([
      { day: dayOf(10, 2), x: 72, anchor: 'start' },
      { day: dayOf(11, 1), x: 511, anchor: 'middle' },
      { day: dayOf(12, 1), x: 950, anchor: 'end' },
    ]);
    expect(chart?.xLabelY).toBe(288);
  });

  it('마지막 기록의 끝에 점을 찍는다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, WIDE);

    expect(chart?.end).toEqual({ x: 950, y: 56 });
  });

  it('최저가가 시작하는 자리의 선 아래에 최저 표시를 붙인다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, WIDE);

    expect(chart?.lowest).toEqual({ price: 298000, x: 331.1, y: 218.8, anchor: 'start' });
  });

  it('알릴 값으로 기간, 최저가, 최고가, 현재가를 담는다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, WIDE);

    expect(chart?.summary).toEqual({
      firstDay: dayOf(10, 2),
      lastDay: TODAY,
      lowest: 298000,
      highest: 320000,
      current: 320000,
    });
  });

  it('1개월은 최근 30일만 그리고, 그 안의 값으로 세로축과 최저를 정한다', () => {
    const chart = buildPriceChart(MOCKUP, 'month', TODAY, WIDE);

    // 11월 2일부터다. 298,000원이던 날은 기간 밖이라 최저는 308,000원이다.
    expect(chart?.summary).toMatchObject({
      firstDay: dayOf(11, 2),
      lastDay: TODAY,
      lowest: 308000,
      highest: 320000,
    });
    expect(chart?.lowest?.price).toBe(308000);
    expect(chart?.xLabels.map((label) => label.day)).toEqual([
      dayOf(11, 2),
      dayOf(11, 16),
      dayOf(12, 1),
    ]);
    // 11월 2~4일, 끊김, 9일부터 다시.
    expect(chart?.path.match(/M/g)).toHaveLength(2);
  });

  it('3개월은 기록이 없던 앞쪽을 비워 둔다', () => {
    const chart = buildPriceChart(MOCKUP, 'quarter', TODAY, WIDE);

    expect(chart?.summary.firstDay).toBe(TODAY - 89);
    // 첫 기록(10월 2일)은 90일 가운데 30번째 날이다.
    const firstX = Number(/^M([\d.]+) /.exec(chart?.path ?? '')?.[1]);
    expect(firstX).toBeCloseTo(72 + (29 / 90) * 878, 1);
  });

  it('마지막 기록이 오늘보다 앞이면 그 날의 끝에서 멈추고 점을 찍는다', () => {
    const history = [record(11, 1, 50000), record(11, 2, 50000), record(11, 3, 48000)];
    const chart = buildPriceChart(history, 'all', dayOf(11, 10), WIDE);

    // 11월 1일부터 10일까지 열흘. 하루는 87.8px이고 3일의 끝은 왼쪽에서 사흘 뒤다.
    expect(chart?.end.x).toBe(335.4);
    expect(chart?.path.endsWith('H335.4')).toBe(true);
    expect(chart?.summary.current).toBe(48000);
  });

  it('기록이 하루뿐이면 그날 하루를 가로 선으로 그리고 최저 표시는 붙이지 않는다', () => {
    const chart = buildPriceChart([record(12, 1, 32900)], 'all', TODAY, WIDE);

    expect(chart?.path).toBe('M72 161.6H950');
    expect(chart?.end).toEqual({ x: 950, y: 161.6 });
    expect(chart?.lowest).toBeNull();
    expect(chart?.xLabels).toEqual([{ day: TODAY, x: 72, anchor: 'start' }]);
    expect(chart?.yTicks.map((tick) => tick.price)).toEqual([32000, 33000, 34000]);
  });

  it('값이 모두 같으면 최저 표시를 붙이지 않는다', () => {
    const chart = buildPriceChart(run([11, 20], [12, 1], 79800), 'all', TODAY, WIDE);

    expect(chart?.lowest).toBeNull();
    expect(chart?.path.match(/V/g)).toBeNull();
  });

  it('이틀이면 가로축에 첫 날과 마지막 날만 적는다', () => {
    const chart = buildPriceChart(run([11, 30], [12, 1], 79800), 'all', TODAY, WIDE);

    expect(chart?.xLabels.map((label) => label.anchor)).toEqual(['start', 'end']);
  });

  it('기록이 없거나 고른 기간에 기록이 없으면 그리지 않는다', () => {
    expect(buildPriceChart([], 'all', TODAY, WIDE)).toBeNull();
    expect(buildPriceChart([], 'month', TODAY, WIDE)).toBeNull();
    expect(buildPriceChart([record(8, 1, 50000)], 'month', TODAY, WIDE)).toBeNull();
    expect(buildPriceChart([record(8, 1, 50000)], 'all', TODAY, WIDE)).not.toBeNull();
  });

  it('품절이었던 날도 같은 선으로 그린다', () => {
    const soldOut = MOCKUP.map((item) => ({ ...item, sold_out: true }));

    expect(buildPriceChart(soldOut, 'all', TODAY, WIDE)?.path).toBe(
      buildPriceChart(MOCKUP, 'all', TODAY, WIDE)?.path,
    );
  });

  it('좁은 화면에서는 높이와 여백을 줄인다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, NARROW);

    expect(chart).toMatchObject({
      width: 335,
      height: 230,
      left: 62,
      right: 325,
      yLabelX: 50,
      xLabelY: 218,
    });
    expect(chart?.yTicks).toEqual([
      { price: 300000, y: 133.3 },
      { price: 310000, y: 88.7 },
      { price: 320000, y: 44 },
    ]);
    expect(chart?.end).toEqual({ x: 325, y: 44 });
  });

  it('치수는 자리의 너비가 아니라 화면이 넓은지 좁은지로 정한다', () => {
    // 화면 너비 599px의 자리(559px)가 600px의 자리(536px)보다 넓지만 좁은 치수를 쓴다.
    expect(buildPriceChart(MOCKUP, 'all', TODAY, { width: 559, compact: true })?.height).toBe(230);
    expect(buildPriceChart(MOCKUP, 'all', TODAY, { width: 536, compact: false })?.height).toBe(300);
    // 불러오는 중의 회색 표시와 높이가 같다 (detail.css의 `.chart-skeleton`).
    expect(buildPriceChart(MOCKUP, 'all', TODAY, { width: 520, compact: true })?.height).toBe(
      44 + 134 + 52,
    );
    expect(buildPriceChart(MOCKUP, 'all', TODAY, { width: 520, compact: false })?.height).toBe(
      56 + 192 + 52,
    );
  });

  it('320px 화면의 너비에서도 선과 글자가 그림 안에 든다', () => {
    const chart = buildPriceChart(MOCKUP, 'all', TODAY, { width: 280, compact: true });

    expect(chart).not.toBeNull();
    if (chart === null) {
      return;
    }
    expect(chart.left).toBeLessThan(chart.right);
    expect(chart.end.x).toBeLessThanOrEqual(chart.width - 5);
    expect(chart.lowest?.y).toBeLessThan(chart.xLabelY - 12);
    expect(chart.xLabels.map((label) => label.x)).toEqual([62, 166, 270]);
  });

  it('최저가가 오른쪽 끝에 있으면 표시를 오른쪽 끝에 맞춰 적는다', () => {
    const history = [...run([11, 1], [11, 29], 50000), ...run([11, 30], [12, 1], 48000)];
    const chart = buildPriceChart(history, 'all', TODAY, WIDE);

    expect(chart?.lowest).toMatchObject({ price: 48000, x: 950, anchor: 'end' });
  });

  it('최저 표시는 가장 낮은 선보다 아래, 가로축 날짜보다 위에 놓인다', () => {
    // 최저가가 세로축의 아래 끝에 놓이는 경우.
    const history = [...run([11, 1], [11, 10], 300000), ...run([11, 11], [12, 1], 320000)];
    const chart = buildPriceChart(history, 'all', TODAY, WIDE);

    expect(chart?.lowest?.y).toBe(270);
    expect(chart?.xLabelY).toBe(288);
  });

  it('금액이 길면 세로축 값을 적을 자리를 넓힌다', () => {
    const history = [record(11, 30, 12500000), record(12, 1, 14800000)];
    const chart = buildPriceChart(history, 'all', TODAY, NARROW);

    expect(chart?.left).toBeGreaterThan(62);
    expect(chart?.yLabelX).toBe((chart?.left ?? 0) - 12);
  });
});
