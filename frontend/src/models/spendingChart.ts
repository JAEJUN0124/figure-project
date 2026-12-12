// 월별 지출 막대의 모양을 계산하는 순수 함수 (docs/screens.md 4.2, 4.3).
// 넓은 화면에서는 열두 달을 세로 막대로, 좁은 화면에서는 구매가 있는 달만 한 줄씩 가로 막대로 그린다.

import { amountTextWidth, roundCoord as round } from './chartMath';

/** 세로 막대 그래프의 치수 (목업 보드 6). 좌표의 단위는 화면의 픽셀이다. */
const HEIGHT = 320;
/** 막대의 아래 끝. 그 바로 아래에 가로선을 긋는다. */
const BAR_BOTTOM = 268;
const BASELINE_Y = 268.5;
/** 가장 많이 쓴 달의 막대 높이. 다른 달은 금액에 비례한다. */
const BAR_MAX_HEIGHT = 240;
/** 금액이 아주 작아도 막대가 보이게 하는 최소 높이. */
const BAR_MIN_HEIGHT = 2;
/** 막대의 굵기. 한 달의 칸이 좁으면 옆 막대와 `BAR_SPACE`만큼 떨어지게 4px 단위로 줄인다. */
const BAR_WIDTH = 44;
const BAR_SPACE = 12;
/** 금액의 글자 밑선과 막대의 위 끝 사이. */
const AMOUNT_GAP = 10;
/** 금액 한 줄의 높이. 옆 달의 금액과 겹치면 이만큼 위로 올린다. */
const AMOUNT_LINE = 16;
/** 옆 달의 금액이나 막대와 띄우는 거리. */
const AMOUNT_SPACE = 4;
/** 금액의 글자가 밑선 아래로 내려오는 높이. */
const AMOUNT_DESCENT = 3;
/** 금액의 글자 밑선이 이보다 위로 가면 글자가 그림 밖으로 잘린다. */
const AMOUNT_MIN_Y = 14;
/** 달 이름의 글자 밑선. */
const MONTH_LABEL_Y = 296;

/** 가로 막대의 최소 길이(%). 금액이 아주 작아도 막대가 보인다. */
const MIN_SHARE = 4;

/** 그 해에 가장 많이 쓴 달의 금액. 구매가 없으면 0. */
function largestAmount(months: readonly number[]): number {
  return Math.max(0, ...months);
}

/** 13px 글자로 적은 금액(`744,000`)의 너비 어림. 숫자 7.4px, 쉼표 3.8px로 넉넉히 잡는다. */
function amountWidth(amount: number): number {
  return amountTextWidth(amount, 7.4, 3.8);
}

/**
 * 그 해에 구매금액이 있는 달이 있는지. 0원으로 적은 구매뿐인 해는 구매 수는 있어도 그릴 막대가 없다.
 */
export function hasSpending(months: readonly number[]): boolean {
  return months.some((amount) => amount > 0);
}

export interface MonthBar {
  /** 1~12 */
  month: number;
  amount: number;
  /** 그 달 칸의 가운데. 달 이름과 금액을 여기에 가운데를 맞춰 적는다. */
  centerX: number;
  /** 막대의 자리. 구매가 없는 달은 null. */
  bar: { x: number; y: number; width: number; height: number } | null;
  /** 막대 위에 적는 금액의 글자 밑선. 구매가 없는 달은 null. */
  amountY: number | null;
  /** 그 해에 가장 많이 쓴 달인지. 금액이 같은 달이 여럿이면 모두 해당한다. */
  largest: boolean;
}

export interface SpendingChart {
  width: number;
  height: number;
  /** 막대 아래에 긋는 가로선의 높이. */
  baselineY: number;
  /** 달 이름의 글자 밑선. */
  monthLabelY: number;
  /** 1월부터 12월까지. */
  months: MonthBar[];
}

/**
 * 열두 달의 구매금액으로 세로 막대 그래프의 모양을 만든다. `width`는 그릴 자리의 너비다.
 * 가장 많이 쓴 달의 막대가 가장 높고, 나머지는 금액에 비례한다.
 *
 * 자리가 좁아 한 달의 칸이 금액의 글자보다 좁으면 글자가 옆 달로 넘어간다.
 * - 옆 달의 막대가 더 높아 글자가 그 막대에 걸치면, 금액을 그 막대 위로 올린다.
 * - 이웃한 두 달의 금액이 같은 높이에서 겹치면, 뒤 달의 금액을 한 줄 위로 올린다.
 * 그 때문에 위로 넘치면 그만큼 그림을 키운다.
 */
export function buildSpendingChart(months: readonly number[], width: number): SpendingChart {
  const largest = largestAmount(months);
  const slot = width / months.length;
  const barWidth = Math.min(BAR_WIDTH, Math.max(4, Math.floor((slot - BAR_SPACE) / 4) * 4));

  const bars: MonthBar[] = months.map((amount, index) => {
    const centerX = round(slot * (index + 0.5));
    if (amount <= 0) {
      return { month: index + 1, amount, centerX, bar: null, amountY: null, largest: false };
    }
    const height = round(Math.max((amount / largest) * BAR_MAX_HEIGHT, BAR_MIN_HEIGHT));
    const y = round(BAR_BOTTOM - height);
    return {
      month: index + 1,
      amount,
      centerX,
      bar: { x: round(centerX - barWidth / 2), y, width: barWidth, height },
      amountY: round(y - AMOUNT_GAP),
      largest: amount === largest,
    };
  });

  let previous: { right: number; y: number } | null = null;
  bars.forEach((month, index) => {
    if (month.amountY === null) {
      previous = null;
      return;
    }
    const half = amountWidth(month.amount) / 2;
    const left = month.centerX - half;
    const right = month.centerX + half;
    let y = month.amountY;
    // 옆 달의 막대가 글자의 높이까지 올라와 있고 글자가 그 막대에 걸치면, 그 막대 위로 올린다.
    for (const neighbor of [bars[index - 1], bars[index + 1]]) {
      const bar = neighbor?.bar ?? null;
      if (
        bar !== null &&
        bar.y < y + AMOUNT_DESCENT &&
        left < bar.x + bar.width + AMOUNT_SPACE &&
        right > bar.x - AMOUNT_SPACE
      ) {
        y = Math.min(y, round(bar.y - AMOUNT_GAP));
      }
    }
    // 바로 앞 달의 금액과 겹치면 한 줄 위로 올린다.
    if (
      previous !== null &&
      left < previous.right + AMOUNT_SPACE &&
      Math.abs(y - previous.y) < AMOUNT_LINE
    ) {
      y = round(previous.y - AMOUNT_LINE);
    }
    month.amountY = y;
    previous = { right, y };
  });

  // 올린 금액이 위로 넘치면 전체를 그만큼 내리고 그림을 키운다.
  const top = Math.min(AMOUNT_MIN_Y, ...bars.map((month) => month.amountY ?? AMOUNT_MIN_Y));
  const drop = AMOUNT_MIN_Y - top;

  return {
    width,
    height: round(HEIGHT + drop),
    baselineY: round(BASELINE_Y + drop),
    monthLabelY: round(MONTH_LABEL_Y + drop),
    months:
      drop === 0
        ? bars
        : bars.map((month) => ({
            ...month,
            bar: month.bar === null ? null : { ...month.bar, y: round(month.bar.y + drop) },
            amountY: month.amountY === null ? null : round(month.amountY + drop),
          })),
  };
}

export interface MonthRow {
  /** 1~12 */
  month: number;
  amount: number;
  /** 가로 막대의 길이. 가장 많이 쓴 달을 100으로 본 백분율이다. */
  share: number;
  /** 그 해에 가장 많이 쓴 달인지. 금액이 같은 달이 여럿이면 모두 해당한다. */
  largest: boolean;
}

/** 구매가 있는 달만 한 줄씩 만든다. 최근 달이 앞에 온다. */
export function spendingRows(months: readonly number[]): MonthRow[] {
  const largest = largestAmount(months);
  const rows: MonthRow[] = [];
  months.forEach((amount, index) => {
    if (amount > 0) {
      rows.push({
        month: index + 1,
        amount,
        share: Math.max(round((amount / largest) * 100), MIN_SHARE),
        largest: amount === largest,
      });
    }
  });
  return rows.reverse();
}
