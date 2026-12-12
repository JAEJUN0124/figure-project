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

/**
 * 글자에서 금액으로 볼 숫자만 남긴다. 전각 글자는 보통 글자로 바꾸고, 소수점부터는 버린다.
 * `330,000.00`을 붙여 넣어도 금액이 100배가 되지 않는다.
 */
function keptDigits(text: string): string {
  const [whole = ''] = text.normalize('NFKC').split('.');
  return whole.replace(/\D/g, '');
}

/** 앞에 붙은 0을 뺀다. `0` 하나는 둔다. */
function withoutLeadingZeros(digits: string): string {
  return digits.replace(/^0+(?=\d)/, '');
}

/** 숫자를 천 단위로 끊는다. `330000` → `330,000`. */
function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+$)/g, ',');
}

/** 글자에 든, 금액으로 볼 숫자의 수. */
export function countDigits(text: string): number {
  return keptDigits(text).length;
}

/** 적은 글자에서 금액으로 볼 숫자만 남기고, 앞에 붙은 0은 뺀다(`0` 하나는 둔다). */
export function amountDigits(text: string): string {
  return withoutLeadingZeros(keptDigits(text));
}

/** 구매금액 입력칸에 보여 줄 값: 숫자만 남기고 천 단위로 끊는다. `330000` → `330,000`. */
export function formatAmountInput(text: string): string {
  return groupThousands(amountDigits(text));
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

/**
 * 구매금액 입력칸을 고친 방법. 브라우저가 알려 주는 입력 종류에서 가려 낸다.
 * - type: 글자를 쳤다
 * - backspace, delete: 커서의 앞이나 뒤 한 글자를 지웠다
 * - other: 붙여 넣기, 잘라 내기 등 그 밖의 것
 */
export type AmountEditKind = 'type' | 'backspace' | 'delete' | 'other';

/** 브라우저의 입력 종류(`InputEvent.inputType`)를 고친 방법으로 바꾼다. */
export function amountEditKind(inputType: string | undefined): AmountEditKind {
  switch (inputType) {
    case 'insertText':
      return 'type';
    case 'deleteContentBackward':
      return 'backspace';
    case 'deleteContentForward':
      return 'delete';
    default:
      return 'other';
  }
}

/** 고친 뒤 입력칸에 보여 줄 값과 커서를 둘 자리. */
export interface AmountEdit {
  value: string;
  caret: number;
}

/**
 * 구매금액 입력칸의 글자가 바뀌었을 때 보여 줄 값과 커서 자리를 정한다.
 * `previous`는 고치기 전에 보이던 값, `typed`는 지금 입력칸에 든 글자, `caret`은 그 안의 커서 자리다.
 * - 숫자만 남기고 천 단위로 끊는다. 커서 앞의 숫자 수를 지켜, 커서가 끝으로 튀지 않는다.
 * - 쉼표만 지웠으면 그 옆의 숫자를 대신 지운다. 그대로 두면 쉼표가 다시 생겨 아무 일도 없던 것처럼 보인다.
 * - 직접 친 점은 다른 글자처럼 무시한다. 소수점부터 버리는 것은 붙여 넣은 값에만 한다.
 */
export function editAmountInput(
  previous: string,
  typed: string,
  caret: number,
  kind: AmountEditKind,
): AmountEdit {
  const clean = (text: string) =>
    kind === 'type' ? text.normalize('NFKC').replace(/\./g, '') : text;
  const kept = keptDigits(clean(typed));
  let digits = withoutLeadingZeros(kept);
  // 앞에서 뺀 0은 커서 앞의 숫자로 세지 않는다.
  const dropped = kept.length - digits.length;
  let digitsBefore = Math.max(0, countDigits(clean(typed.slice(0, caret))) - dropped);

  const removedComma =
    (kind === 'backspace' || kind === 'delete') &&
    typed.length === previous.length - 1 &&
    digits === amountDigits(previous);
  if (removedComma) {
    // Backspace는 쉼표 앞의 숫자를, Delete는 쉼표 뒤의 숫자를 지운다.
    const index = kind === 'backspace' ? digitsBefore - 1 : digitsBefore;
    if (index >= 0 && index < digits.length) {
      digits = withoutLeadingZeros(digits.slice(0, index) + digits.slice(index + 1));
      if (kind === 'backspace') {
        digitsBefore -= 1;
      }
    }
  }

  const value = groupThousands(digits);
  return { value, caret: caretAfterDigits(value, digitsBefore) };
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

/** 적어 둔 기록을 입력칸의 값으로 옮긴다. 없는 쪽은 비워 둔다. */
export function recordedPurchaseInput(
  item: Pick<Item, 'purchase_price' | 'purchase_date'>,
): PurchaseInput {
  return {
    amount: item.purchase_price === null ? '' : formatAmountInput(String(item.purchase_price)),
    date: item.purchase_date ?? '',
  };
}

/**
 * 입력칸이 처음 놓일 때(화면을 열었을 때, 상태를 보유로 바꿨을 때) 넣어 둘 값.
 * 적어 둔 기록이 없으면 마지막으로 수집한 가격과 오늘을 미리 넣는다. 미리 넣은 값은 `저장`을 눌러야 기록된다.
 * 기록을 지운 뒤에는 이것을 쓰지 않고 비워 둔다. 다시 채우면 지워지지 않은 것처럼 보인다.
 */
export function initialPurchaseInput(
  item: Pick<Item, 'price' | 'purchase_price' | 'purchase_date'>,
  today: string,
): PurchaseInput {
  if (item.purchase_price !== null || item.purchase_date !== null) {
    return recordedPurchaseInput(item);
  }
  return {
    amount: item.price === null ? '' : formatAmountInput(String(item.price)),
    date: today,
  };
}

/** PATCH /api/items/<id>에 보낼 구매 기록. 둘을 늘 함께 보낸다. */
export interface PurchasePatch {
  purchase_price: number | null;
  purchase_date: string | null;
}

/** 규칙에 맞지 않는 값이 든 입력칸. */
export type PurchaseField = 'amount' | 'date';

export type PurchaseParse =
  | { ok: true; patch: PurchasePatch }
  | { ok: false; field: PurchaseField; message: string };

/**
 * 입력칸의 값으로 저장할 값을 만든다. 구매금액을 비웠으면 기록을 지우는 값(둘 다 null)이다.
 * 규칙에 맞지 않으면 어느 입력칸인지와 그 아래에 보여 줄 이유를 돌려준다.
 * `today`는 오늘 날짜(`2026-12-13`)다.
 */
export function parsePurchaseInput(input: PurchaseInput, today: string): PurchaseParse {
  const digits = amountDigits(input.amount);
  if (digits === '') {
    return { ok: true, patch: { purchase_price: null, purchase_date: null } };
  }
  // 자릿수를 먼저 본다. 아주 긴 숫자는 수로 바꾸면 정확하지 않다.
  if (digits.length > String(PURCHASE_PRICE_MAX).length || Number(digits) > PURCHASE_PRICE_MAX) {
    return { ok: false, field: 'amount', message: '구매금액은 1억 원까지 넣을 수 있습니다.' };
  }
  const date = input.date.trim();
  if (input.dateUnreadable === true || (date !== '' && !isDateInRange(date, today))) {
    return {
      ok: false,
      field: 'date',
      message: '구매일은 2000년 1월 1일부터 오늘까지 넣을 수 있습니다.',
    };
  }
  return {
    ok: true,
    patch: { purchase_price: Number(digits), purchase_date: date === '' ? null : date },
  };
}
