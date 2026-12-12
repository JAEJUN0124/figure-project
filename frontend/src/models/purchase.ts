// 구매 기록 입력칸의 값을 다루는 순수 함수 (docs/screens.md 3.2, docs/api.md 2.4).
// 규칙은 서버와 같게 두지만, 저장할 수 있는지는 서버가 정한다.

import type { Item } from './types';

/** 구매금액의 상한: 1억 원. */
export const PURCHASE_PRICE_MAX = 100_000_000;
/** 구매일로 넣을 수 있는 가장 이른 날. */
export const PURCHASE_DATE_MIN = '2000-01-01';

const DATE_FORMAT = /^(\d{4})-(\d{2})-(\d{2})$/;

/** PC의 현지 날짜를 `2026-11-03`처럼 적는다. 날짜 입력칸의 값과 API의 날짜가 이 형식이다. */
export function localDateString(time: number): string {
  const date = new Date(time);
  const year = String(date.getFullYear()).padStart(4, '0');
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

/** 글자에서 숫자만 남긴다. 전각 숫자는 보통 숫자로 바꾼다. */
function onlyDigits(text: string): string {
  return text.normalize('NFKC').replace(/\D/g, '');
}

/** 글자에 든 숫자의 수. */
export function countDigits(text: string): number {
  return onlyDigits(text).length;
}

/** 적은 글자에서 숫자만 남기고, 앞에 붙은 0은 뺀다(`0` 하나는 둔다). */
export function amountDigits(text: string): string {
  return onlyDigits(text).replace(/^0+(?=\d)/, '');
}

/** 구매금액 입력칸에 보여 줄 값: 숫자만 남기고 천 단위로 끊는다. `330000` → `330,000`. */
export function formatAmountInput(text: string): string {
  return amountDigits(text).replace(/\B(?=(\d{3})+$)/g, ',');
}

/**
 * 천 단위로 끊은 값에서 커서를 둘 자리. 커서 앞에 숫자가 `digitsBefore`개 오게 한다.
 * 값을 고쳐 적어도 치던 자리에서 커서가 끝으로 튀지 않게 하는 데 쓴다.
 */
export function caretAfterDigits(formatted: string, digitsBefore: number): number {
  if (digitsBefore <= 0) {
    return 0;
  }
  let seen = 0;
  for (let index = 0; index < formatted.length; index += 1) {
    if (/\d/.test(formatted.charAt(index))) {
      seen += 1;
      if (seen === digitsBefore) {
        return index + 1;
      }
    }
  }
  return formatted.length;
}

/** 실제로 있는 날짜이고 2000-01-01부터 오늘까지인지. */
function isDateInRange(date: string, today: string): boolean {
  const match = DATE_FORMAT.exec(date);
  if (match === null) {
    return false;
  }
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const real = new Date(Date.UTC(year, month - 1, day));
  if (
    real.getUTCFullYear() !== year ||
    real.getUTCMonth() !== month - 1 ||
    real.getUTCDate() !== day
  ) {
    return false;
  }
  // 형식이 같으므로 글자 순서가 곧 날짜 순서다.
  return date >= PURCHASE_DATE_MIN && date <= today;
}

/** 구매 기록 입력칸 둘의 값. */
export interface PurchaseInput {
  /** 구매금액. 천 단위로 끊은 글자이거나 빈 값. */
  amount: string;
  /** 구매일(`2026-11-03`)이거나 빈 값. */
  date: string;
  /** 날짜 입력칸에 날짜로 읽을 수 없는 값이 적혀 있다. 그때 `date`는 빈 값으로 온다. */
  dateUnreadable?: boolean;
}

/**
 * 입력칸에 처음 넣어 둘 값. 적어 둔 기록이 없으면 마지막으로 수집한 가격과 오늘을 미리 넣는다.
 * 미리 넣은 값은 `저장`을 눌러야 기록된다.
 */
export function initialPurchaseInput(
  item: Pick<Item, 'price' | 'purchase_price' | 'purchase_date'>,
  today: string,
): PurchaseInput {
  const recorded = item.purchase_price !== null || item.purchase_date !== null;
  const amount = recorded ? item.purchase_price : item.price;
  return {
    amount: amount === null ? '' : formatAmountInput(String(amount)),
    date: recorded ? (item.purchase_date ?? '') : today,
  };
}

/** PATCH /api/items/<id>에 보낼 구매 기록. 둘을 늘 함께 보낸다. */
export interface PurchasePatch {
  purchase_price: number | null;
  purchase_date: string | null;
}

export type PurchaseParse = { ok: true; patch: PurchasePatch } | { ok: false; message: string };

/**
 * 입력칸의 값으로 저장할 값을 만든다. 구매금액을 비웠으면 기록을 지우는 값(둘 다 null)이다.
 * 규칙에 맞지 않으면 입력칸 아래에 보여 줄 이유를 돌려준다. `today`는 오늘 날짜(`2026-12-13`)다.
 */
export function parsePurchaseInput(input: PurchaseInput, today: string): PurchaseParse {
  const digits = amountDigits(input.amount);
  if (digits === '') {
    return { ok: true, patch: { purchase_price: null, purchase_date: null } };
  }
  // 자릿수를 먼저 본다. 아주 긴 숫자는 수로 바꾸면 정확하지 않다.
  if (digits.length > String(PURCHASE_PRICE_MAX).length || Number(digits) > PURCHASE_PRICE_MAX) {
    return { ok: false, message: '구매금액은 1억 원까지 넣을 수 있습니다.' };
  }
  const date = input.date.trim();
  if (input.dateUnreadable === true || (date !== '' && !isDateInRange(date, today))) {
    return { ok: false, message: '구매일은 2000년 1월 1일부터 오늘까지 넣을 수 있습니다.' };
  }
  return {
    ok: true,
    patch: { purchase_price: Number(digits), purchase_date: date === '' ? null : date },
  };
}
