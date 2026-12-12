// 가격 그래프의 모양을 계산하는 순수 함수 (docs/screens.md 3.1).
// 화면은 여기서 나온 좌표를 SVG에 그대로 옮긴다. 좌표의 단위는 화면의 픽셀이다.

import { amountTextWidth, roundCoord as round } from './chartMath';
import type { PriceRecord } from './types';

const DAY_MS = 86_400_000;

/** 기간 고르기의 값: 1개월, 3개월, 전체. */
export const CHART_PERIODS = ['month', 'quarter', 'all'] as const;

export type ChartPeriod = (typeof CHART_PERIODS)[number];

/** 기간에 드는 날 수. 오늘까지 센다. `전체`는 첫 기록의 날부터라 정해진 수가 없다. */
const PERIOD_DAYS: Record<Exclude<ChartPeriod, 'all'>, number> = { month: 30, quarter: 90 };

/**
 * PC의 현지 날짜에 붙인 번호. 하루에 1씩 커져서 두 번호의 차가 곧 날 수다.
 * 서머타임으로 하루가 23시간이나 25시간인 날에도 어긋나지 않게 연·월·일만으로 만든다.
 */
export function dayNumber(time: number): number {
  const date = new Date(time);
  return Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / DAY_MS;
}

export interface CalendarDay {
  year: number;
  /** 1~12 */
  month: number;
  day: number;
}

/** 날짜 번호를 연·월·일로 되돌린다. */
export function calendarDay(day: number): CalendarDay {
  const date = new Date(day * DAY_MS);
  return { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate() };
}

export interface DayPrice {
  /** `dayNumber`로 만든 날짜 번호. */
  day: number;
  price: number;
}

/**
 * 날짜마다 값 하나를 고른다. 같은 날에 기록이 여럿이면 마지막 값이다.
 * 날짜순으로 돌려주고, 시각을 읽을 수 없는 기록은 뺀다.
 */
export function dailyPrices(history: readonly PriceRecord[]): DayPrice[] {
  const latest = new Map<number, { time: number; price: number }>();
  for (const record of history) {
    const time = Date.parse(record.fetched_at);
    if (Number.isNaN(time)) {
      continue;
    }
    const day = dayNumber(time);
    const seen = latest.get(day);
    if (seen === undefined || time >= seen.time) {
      latest.set(day, { time, price: record.price });
    }
  }
  return [...latest]
    .map(([day, { price }]) => ({ day, price }))
    .sort((a, b) => a.day - b.day);
}

export interface DayRange {
  first: number;
  last: number;
}

/**
 * 가로축의 범위: 고른 기간의 첫 날부터 오늘까지. `전체`는 첫 기록의 날부터다.
 * 기록이 하나도 없는 `전체`는 범위가 없다(null).
 */
export function periodRange(
  period: ChartPeriod,
  days: readonly DayPrice[],
  today: number,
): DayRange | null {
  // PC 시계를 뒤로 돌려 기록이 오늘보다 뒤에 있으면 그 날까지 넓힌다.
  const last = Math.max(today, days.at(-1)?.day ?? today);
  if (period !== 'all') {
    return { first: last - PERIOD_DAYS[period] + 1, last };
  }
  const firstRecorded = days[0]?.day;
  return firstRecorded === undefined ? null : { first: firstRecorded, last };
}

export interface PriceScale {
  /** 세로축의 아래 끝과 위 끝. 보이는 값이 모두 이 안에 든다. */
  low: number;
  high: number;
  /** 값을 적을 눈금. 작은 값부터. */
  ticks: number[];
}

const MIN_TICKS = 3;
const MAX_TICKS = 4;

/** `value` 이상인 가장 작은 깔끔한 간격: 1, 2, 5에 10의 거듭제곱을 곱한 값. */
function stepAtLeast(value: number): number {
  const unit = 10 ** Math.floor(Math.log10(value));
  for (const multiplier of [1, 2, 5]) {
    if (multiplier * unit >= value) {
      return multiplier * unit;
    }
  }
  return 10 * unit;
}

/** 최저가부터 최고가 위의 첫 눈금까지, 간격의 배수가 몇 개 놓이는지. */
function countTicks(min: number, max: number, step: number): number {
  return Math.ceil(max / step) - Math.ceil(min / step) + 1;
}

/** 눈금이 네 개를 넘지 않는 가장 작은 간격. */
function pickStep(min: number, max: number): number {
  let unit = 10 ** Math.max(0, Math.floor(Math.log10(max - min)) - 1);
  for (;;) {
    for (const multiplier of [1, 2, 5]) {
      const step = multiplier * unit;
      if (countTicks(min, max, step) <= MAX_TICKS) {
        return step;
      }
    }
    unit *= 10;
  }
}

/** 값이 모두 같을 때: 그 값이 가운데쯤 오게 위아래로 한 칸씩 둔다. */
function flatScale(price: number): PriceScale {
  const step = stepAtLeast(Math.max(price * 0.02, 1));
  const low = Math.max(Math.round(price / step) * step - step, 0);
  return { low, high: low + 2 * step, ticks: [low, low + step, low + 2 * step] };
}

/**
 * 세로축: 보이는 값의 최저와 최고를 담는 범위와, 깔끔한 값의 눈금 서너 개.
 * 범위는 눈금 간격에 맞춰 넓히고, 눈금은 최저가 아래로는 적지 않는다.
 * 그래서 가장 낮은 선 아래에 `최저` 표시를 붙일 자리가 남는다.
 */
export function priceScale(min: number, max: number): PriceScale {
  if (min >= max) {
    return flatScale(min);
  }
  const step = pickStep(min, max);
  const low = Math.floor(min / step) * step;
  let high = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let tick = Math.ceil(min / step) * step; tick <= high; tick += step) {
    ticks.push(tick);
  }
  // 눈금이 셋이 안 되면 최저가 아래의 값도 적고, 그래도 모자라면 위로 한 칸 넓힌다.
  if (ticks.length < MIN_TICKS && low < min) {
    ticks.unshift(low);
  }
  while (ticks.length < MIN_TICKS) {
    high += step;
    ticks.push(high);
  }
  return { low, high, ticks };
}

/** 그래프의 치수. 좁은 화면에서는 높이와 여백을 줄인다 (목업 보드 3, 5-1). */
interface Layout {
  height: number;
  /** 세로축의 위 끝과 아래 끝이 놓이는 높이. */
  top: number;
  bottom: number;
  /** 세로축 값을 적을 자리까지 포함한 왼쪽 여백. 값이 길면 더 넓힌다. */
  left: number;
  /** 가로축 날짜의 글자 밑선. */
  xLabelY: number;
}

const WIDE: Layout = { height: 300, top: 56, bottom: 248, left: 72, xLabelY: 288 };
const NARROW: Layout = { height: 230, top: 44, bottom: 178, left: 62, xLabelY: 218 };

/** 그래프를 그릴 자리. */
export interface ChartSpace {
  /** 자리의 너비(px). */
  width: number;
  /**
   * 좁은 화면의 치수를 쓸지. 자리의 너비가 아니라 화면 너비(600px)로 정한다.
   * 불러오는 중의 회색 표시가 같은 기준으로 바뀌고, 스크롤바가 생겼다 없어져도 흔들리지 않는다.
   */
  compact: boolean;
}

/** 오른쪽 여백. 끝에 찍는 점(반지름 5px)이 잘리지 않는다. */
const RIGHT_PAD = 10;
/** 세로축 값과 눈금 선 사이. */
const AXIS_GAP = 12;
/** `최저` 표시의 글자 밑선이 선에서 내려가는 거리. */
const LOWEST_DROP = 22;
/** 12px 글자로 적은 `최저 `의 너비 어림. */
const LOWEST_PREFIX_WIDTH = 28;

/** 12px 글자로 적은 금액(`300,000`)의 너비 어림. 숫자 7px, 쉼표 3.5px로 넉넉히 잡는다. */
function amountWidth(price: number): number {
  return amountTextWidth(price, 7, 3.5);
}

export type TextAnchor = 'start' | 'middle' | 'end';

export interface PriceChart {
  width: number;
  height: number;
  /** 눈금 선의 왼쪽 끝과 오른쪽 끝. 가격 선도 이 사이에 그린다. */
  left: number;
  right: number;
  /** 세로축 눈금. 값은 `yLabelX`에 오른쪽 끝을 맞춰 적는다. */
  yTicks: { price: number; y: number }[];
  yLabelX: number;
  /** 가로축에 적는 날짜: 첫 날, 가운데, 마지막 날. */
  xLabels: { day: number; x: number; anchor: TextAnchor }[];
  xLabelY: number;
  /** 계단 선. SVG `path`의 `d` 값이고, 기록이 없는 날에서 끊긴다. */
  path: string;
  /** 마지막 기록의 끝에 찍는 점. */
  end: { x: number; y: number };
  /** `최저` 표시. 값이 하나뿐이거나 모두 같으면 null. */
  lowest: { price: number; x: number; y: number; anchor: TextAnchor } | null;
  /** 화면 읽기 프로그램에 알릴 값: 기간, 최저가, 최고가, 현재가. */
  summary: { firstDay: number; lastDay: number; lowest: number; highest: number; current: number };
}

/**
 * 가격 기록으로 그래프의 모양을 만든다. `today`는 오늘의 날짜 번호, `space`는 그릴 자리다.
 * 고른 기간에 기록이 하나도 없으면 null.
 *
 * 한 날의 값은 그날 하루 동안 이어지는 가로 선이다. 다음 날의 값이 있으면 세로 선으로 이어 계단이 되고,
 * 없으면 그날의 끝에서 끊는다.
 */
export function buildPriceChart(
  history: readonly PriceRecord[],
  period: ChartPeriod,
  today: number,
  space: ChartSpace,
): PriceChart | null {
  const { width, compact } = space;
  const days = dailyPrices(history);
  const range = periodRange(period, days, today);
  if (range === null) {
    return null;
  }
  const visible = days.filter((point) => point.day >= range.first && point.day <= range.last);
  const lastPoint = visible.at(-1);
  if (lastPoint === undefined) {
    return null;
  }

  const prices = visible.map((point) => point.price);
  const lowest = Math.min(...prices);
  const highest = Math.max(...prices);
  const scale = priceScale(lowest, highest);

  const layout = compact ? NARROW : WIDE;
  const labelWidth = Math.max(...scale.ticks.map(amountWidth));
  const left = Math.max(layout.left, Math.ceil(labelWidth) + AXIS_GAP);
  const right = width - RIGHT_PAD;
  const dayCount = range.last - range.first + 1;

  /** 그 날이 시작하는 자리. 하루는 여기서 다음 날이 시작하는 자리까지다. */
  const dayStart = (day: number) => round(left + ((day - range.first) / dayCount) * (right - left));
  const priceY = (price: number) =>
    round(
      layout.bottom -
        ((price - scale.low) / (scale.high - scale.low)) * (layout.bottom - layout.top),
    );

  const path: string[] = [];
  let previous: DayPrice | undefined;
  for (const point of visible) {
    if (previous === undefined || point.day !== previous.day + 1) {
      // 앞날의 기록이 없다. 앞선 선을 그 날의 끝에서 멈추고 새 선을 시작한다.
      if (previous !== undefined) {
        path.push(`H${dayStart(previous.day + 1)}`);
      }
      path.push(`M${dayStart(point.day)} ${priceY(point.price)}`);
    } else if (point.price !== previous.price) {
      path.push(`H${dayStart(point.day)}V${priceY(point.price)}`);
    }
    previous = point;
  }
  const endX = dayStart(lastPoint.day + 1);
  path.push(`H${endX}`);

  const middleDay = range.first + Math.floor((range.last - range.first) / 2);
  const xLabels = [...new Set([range.first, middleDay, range.last])].map((day) => {
    if (day === range.first) {
      return { day, x: left, anchor: 'start' as const };
    }
    if (day === range.last) {
      return { day, x: right, anchor: 'end' as const };
    }
    return { day, x: round((dayStart(day) + dayStart(day + 1)) / 2), anchor: 'middle' as const };
  });

  let lowestMark: PriceChart['lowest'] = null;
  const lowestPoint = visible.find((point) => point.price === lowest);
  if (lowest !== highest && lowestPoint !== undefined) {
    const x = dayStart(lowestPoint.day);
    // 오른쪽 끝에 가까워 글자가 넘치면 오른쪽 끝에 맞춰 적는다.
    const fits = x + LOWEST_PREFIX_WIDTH + amountWidth(lowest) <= right;
    lowestMark = {
      price: lowest,
      x: fits ? x : right,
      y: round(priceY(lowest) + LOWEST_DROP),
      anchor: fits ? 'start' : 'end',
    };
  }

  return {
    width,
    height: layout.height,
    left,
    right,
    yTicks: scale.ticks.map((price) => ({ price, y: priceY(price) })),
    yLabelX: left - AXIS_GAP,
    xLabels,
    xLabelY: layout.xLabelY,
    path: path.join(''),
    end: { x: endX, y: priceY(lastPoint.price) },
    lowest: lowestMark,
    summary: {
      firstDay: range.first,
      lastDay: range.last,
      lowest,
      highest,
      current: lastPoint.price,
    },
  };
}
