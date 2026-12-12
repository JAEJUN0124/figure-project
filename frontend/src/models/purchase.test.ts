import { describe, expect, it } from 'vitest';
import {
  amountDigits,
  caretAfterDigits,
  countDigits,
  formatAmountInput,
  initialPurchaseInput,
  localDateString,
  parsePurchaseInput,
  PURCHASE_PRICE_MAX,
} from './purchase';

const TODAY = '2026-12-13';

function message(result: ReturnType<typeof parsePurchaseInput>): string | null {
  return result.ok ? null : result.message;
}

describe('localDateString', () => {
  it('PC의 현지 날짜를 연-월-일로 적는다', () => {
    expect(localDateString(new Date(2026, 11, 13, 9, 30).getTime())).toBe('2026-12-13');
    expect(localDateString(new Date(2026, 0, 5, 12, 0).getTime())).toBe('2026-01-05');
  });

  it('자정 바로 앞뒤는 서로 다른 날이다', () => {
    expect(localDateString(new Date(2026, 11, 13, 23, 59, 59).getTime())).toBe('2026-12-13');
    expect(localDateString(new Date(2026, 11, 14, 0, 0, 0).getTime())).toBe('2026-12-14');
  });
});

describe('amountDigits', () => {
  it('숫자만 남긴다', () => {
    expect(amountDigits('330,000')).toBe('330000');
    expect(amountDigits(' 33만 원 ')).toBe('33');
    expect(amountDigits('-1,000.5')).toBe('10005');
    expect(amountDigits('abc')).toBe('');
    expect(amountDigits('')).toBe('');
  });

  it('앞에 붙은 0은 빼고, 0 하나는 둔다', () => {
    expect(amountDigits('00120')).toBe('120');
    expect(amountDigits('0')).toBe('0');
    expect(amountDigits('000')).toBe('0');
  });

  it('전각 숫자는 보통 숫자로 바꾼다', () => {
    expect(amountDigits('３３０，０００')).toBe('330000');
  });
});

describe('formatAmountInput', () => {
  it('천 단위로 끊는다', () => {
    expect(formatAmountInput('330000')).toBe('330,000');
    expect(formatAmountInput('1234567')).toBe('1,234,567');
    expect(formatAmountInput('100000000')).toBe('100,000,000');
    expect(formatAmountInput('999')).toBe('999');
  });

  it('이미 끊어 둔 값에 글자를 더해도 다시 맞춘다', () => {
    expect(formatAmountInput('330,0001')).toBe('3,300,001');
    expect(formatAmountInput('33,000')).toBe('33,000');
    expect(formatAmountInput('3a30,000')).toBe('330,000');
  });

  it('숫자가 없으면 빈 값이다', () => {
    expect(formatAmountInput('')).toBe('');
    expect(formatAmountInput('원')).toBe('');
  });
});

describe('countDigits', () => {
  it('쉼표와 글자를 빼고 숫자만 센다', () => {
    expect(countDigits('330,000')).toBe(6);
    expect(countDigits('3a3')).toBe(2);
    expect(countDigits('３３')).toBe(2);
    expect(countDigits('')).toBe(0);
  });
});

describe('caretAfterDigits', () => {
  it('커서 앞에 숫자가 그만큼 오는 자리를 찾는다', () => {
    expect(caretAfterDigits('330,000', 1)).toBe(1);
    expect(caretAfterDigits('330,000', 3)).toBe(3);
    expect(caretAfterDigits('330,000', 4)).toBe(5);
    expect(caretAfterDigits('1,234,567', 1)).toBe(1);
    expect(caretAfterDigits('1,234,567', 2)).toBe(3);
    expect(caretAfterDigits('1,234,567', 7)).toBe(9);
  });

  it('숫자가 없으면 맨 앞, 모자라면 맨 끝이다', () => {
    expect(caretAfterDigits('330,000', 0)).toBe(0);
    expect(caretAfterDigits('330,000', 9)).toBe(7);
    expect(caretAfterDigits('', 2)).toBe(0);
  });

  it('고쳐 적기 전의 커서 자리에서 숫자를 센 값과 짝이 맞는다', () => {
    // `330,000`의 쉼표 뒤에 1을 쳤다: `330,1000`, 커서는 다섯 글자 뒤.
    const typed = '330,1000';
    const digitsBefore = countDigits(typed.slice(0, 5));
    const formatted = formatAmountInput(typed);

    expect(formatted).toBe('3,301,000');
    // 방금 친 1의 바로 뒤.
    expect(formatted.slice(0, caretAfterDigits(formatted, digitsBefore))).toBe('3,301');
  });
});

describe('initialPurchaseInput', () => {
  it('적어 둔 기록이 없으면 마지막으로 수집한 가격과 오늘을 미리 넣는다', () => {
    const input = initialPurchaseInput(
      { price: 345000, purchase_price: null, purchase_date: null },
      TODAY,
    );
    expect(input).toEqual({ amount: '345,000', date: TODAY });
  });

  it('수집한 가격도 없으면 구매금액은 비워 둔다', () => {
    const input = initialPurchaseInput(
      { price: null, purchase_price: null, purchase_date: null },
      TODAY,
    );
    expect(input).toEqual({ amount: '', date: TODAY });
  });

  it('적어 둔 기록이 있으면 그 값을 넣는다', () => {
    const input = initialPurchaseInput(
      { price: 345000, purchase_price: 330000, purchase_date: '2026-11-28' },
      TODAY,
    );
    expect(input).toEqual({ amount: '330,000', date: '2026-11-28' });
  });

  it('한쪽만 적어 둔 기록은 없는 쪽을 미리 채우지 않는다', () => {
    expect(
      initialPurchaseInput({ price: 345000, purchase_price: 330000, purchase_date: null }, TODAY),
    ).toEqual({ amount: '330,000', date: '' });
    expect(
      initialPurchaseInput(
        { price: 345000, purchase_price: null, purchase_date: '2026-11-28' },
        TODAY,
      ),
    ).toEqual({ amount: '', date: '2026-11-28' });
  });

  it('0원으로 적어 둔 기록도 기록이다', () => {
    const input = initialPurchaseInput(
      { price: 345000, purchase_price: 0, purchase_date: '2026-11-28' },
      TODAY,
    );
    expect(input.amount).toBe('0');
  });
});

describe('parsePurchaseInput', () => {
  it('천 단위로 끊은 금액을 정수로 바꿔 구매일과 함께 보낸다', () => {
    expect(parsePurchaseInput({ amount: '330,000', date: '2026-11-03' }, TODAY)).toEqual({
      ok: true,
      patch: { purchase_price: 330000, purchase_date: '2026-11-03' },
    });
  });

  it('구매금액을 비웠으면 기록을 지운다', () => {
    const cleared = { ok: true, patch: { purchase_price: null, purchase_date: null } };
    expect(parsePurchaseInput({ amount: '', date: '2026-11-03' }, TODAY)).toEqual(cleared);
    expect(parsePurchaseInput({ amount: '   ', date: '' }, TODAY)).toEqual(cleared);
    // 지울 때는 구매일에 무엇이 적혀 있든 따지지 않는다.
    expect(parsePurchaseInput({ amount: '', date: '2099-01-01' }, TODAY)).toEqual(cleared);
    expect(parsePurchaseInput({ amount: '', date: '', dateUnreadable: true }, TODAY)).toEqual(
      cleared,
    );
  });

  it('구매일을 비웠으면 구매금액만 적는다', () => {
    expect(parsePurchaseInput({ amount: '330,000', date: '' }, TODAY)).toEqual({
      ok: true,
      patch: { purchase_price: 330000, purchase_date: null },
    });
  });

  it('0원과 1억 원은 넣을 수 있다', () => {
    expect(parsePurchaseInput({ amount: '0', date: TODAY }, TODAY)).toMatchObject({
      ok: true,
      patch: { purchase_price: 0 },
    });
    expect(parsePurchaseInput({ amount: '100,000,000', date: TODAY }, TODAY)).toMatchObject({
      ok: true,
      patch: { purchase_price: PURCHASE_PRICE_MAX },
    });
  });

  it.each(['100,000,001', '999,999,999', '1,000,000,000', '123456789012345678901234567890'])(
    '1억 원을 넘는 금액(%s)은 이유를 돌려준다',
    (amount) => {
      expect(message(parsePurchaseInput({ amount, date: TODAY }, TODAY))).toBe(
        '구매금액은 1억 원까지 넣을 수 있습니다.',
      );
    },
  );

  it('2000년 1월 1일과 오늘은 넣을 수 있다', () => {
    expect(parsePurchaseInput({ amount: '1', date: '2000-01-01' }, TODAY).ok).toBe(true);
    expect(parsePurchaseInput({ amount: '1', date: TODAY }, TODAY).ok).toBe(true);
  });

  it.each([
    ['2000년보다 앞', '1999-12-31'],
    ['내일', '2026-12-14'],
    ['먼 뒷날', '2099-01-01'],
    ['없는 날짜', '2026-02-30'],
    ['없는 달', '2026-13-01'],
    ['형식이 다름', '2026/11/03'],
    ['자릿수가 모자람', '2026-1-3'],
    ['날짜가 아님', '어제'],
  ])('넣을 수 없는 구매일(%s)은 이유를 돌려준다', (_name, date) => {
    expect(message(parsePurchaseInput({ amount: '330,000', date }, TODAY))).toBe(
      '구매일은 2000년 1월 1일부터 오늘까지 넣을 수 있습니다.',
    );
  });

  it('날짜를 치다 만 값은 빈 날짜로 저장하지 않고 이유를 돌려준다', () => {
    const result = parsePurchaseInput({ amount: '330,000', date: '', dateUnreadable: true }, TODAY);
    expect(result.ok).toBe(false);
  });

  it('윤년의 2월 29일은 있는 날짜다', () => {
    expect(parsePurchaseInput({ amount: '1', date: '2024-02-29' }, TODAY).ok).toBe(true);
    expect(parsePurchaseInput({ amount: '1', date: '2025-02-29' }, TODAY).ok).toBe(false);
  });
});
