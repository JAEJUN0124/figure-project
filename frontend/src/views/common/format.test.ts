import { describe, expect, it } from 'vitest';
import {
  describeChange,
  formatAmount,
  formatAttention,
  formatBackupSummary,
  formatDottedDate,
  formatExactTime,
  formatLongDate,
  formatMonthDay,
  formatRelativeTime,
  formatResultCount,
  formatSpendingSummary,
} from './format';

describe('formatAmount', () => {
  it('천 단위로 끊는다', () => {
    expect(formatAmount(32900)).toBe('32,900');
    expect(formatAmount(499000)).toBe('499,000');
    expect(formatAmount(10000000)).toBe('10,000,000');
  });

  it('천 원 미만은 쉼표 없이 적는다', () => {
    expect(formatAmount(1)).toBe('1');
    expect(formatAmount(900)).toBe('900');
  });
});

describe('formatRelativeTime', () => {
  const now = Date.parse('2026-11-30T12:00:00Z');
  const ago = (ms: number) => new Date(now - ms).toISOString();
  const MINUTE = 60_000;
  const HOUR = 60 * MINUTE;
  const DAY = 24 * HOUR;

  it('1분이 안 되면 방금', () => {
    expect(formatRelativeTime(ago(0), now)).toBe('방금');
    expect(formatRelativeTime(ago(59_000), now)).toBe('방금');
  });

  it('미래로 보이는 시각도 방금', () => {
    expect(formatRelativeTime(ago(-5 * MINUTE), now)).toBe('방금');
  });

  it('하루가 안 되면 분, 시간 단위로 내림한다', () => {
    expect(formatRelativeTime(ago(MINUTE), now)).toBe('1분 전');
    expect(formatRelativeTime(ago(59 * MINUTE + 59_000), now)).toBe('59분 전');
    expect(formatRelativeTime(ago(HOUR), now)).toBe('1시간 전');
    expect(formatRelativeTime(ago(3 * HOUR + 40 * MINUTE), now)).toBe('3시간 전');
    expect(formatRelativeTime(ago(23 * HOUR + 59 * MINUTE), now)).toBe('23시간 전');
  });

  it('하루가 넘으면 어제, 며칠 전으로 적는다', () => {
    expect(formatRelativeTime(ago(DAY), now)).toBe('어제');
    expect(formatRelativeTime(ago(2 * DAY), now)).toBe('2일 전');
    expect(formatRelativeTime(ago(29 * DAY), now)).toBe('29일 전');
  });

  it('하루가 넘은 시각은 지난 시간이 아니라 달력 날짜로 센다', () => {
    // PC의 현지 시각으로 30일 0시 30분에 보면, 28일 23시 30분은 25시간 전이지만 그저께다.
    const localNow = new Date(2026, 10, 30, 0, 30).getTime();
    const dayBeforeYesterday = new Date(2026, 10, 28, 23, 30).toISOString();
    const yesterday = new Date(2026, 10, 29, 0, 10).toISOString();
    expect(formatRelativeTime(dayBeforeYesterday, localNow)).toBe('2일 전');
    expect(formatRelativeTime(yesterday, localNow)).toBe('어제');
  });

  it('30일부터는 날짜로 적는다', () => {
    expect(formatRelativeTime(ago(30 * DAY), now)).toMatch(/^2026\.1[01]\.\d{2}$/);
    expect(formatRelativeTime(ago(45 * DAY), now)).toMatch(/^2026\.10\.\d{2}$/);
  });

  it('API가 주는 초 단위 UTC 문자열을 읽는다', () => {
    expect(formatRelativeTime('2026-11-30T09:00:00Z', now)).toBe('3시간 전');
  });

  it('읽을 수 없는 값이면 null', () => {
    expect(formatRelativeTime('어제', now)).toBeNull();
    expect(formatExactTime('')).toBeNull();
  });
});

describe('formatExactTime', () => {
  it('연월일과 시분을 담는다', () => {
    const text = formatExactTime('2026-11-30T04:00:12Z');
    expect(text).toContain('2026년');
    expect(text).toMatch(/\d{1,2}:\d{2}/);
  });
});

describe('formatResultCount', () => {
  it('전체가 더 많으면 전체 수와 보여 준 수를 함께 적는다', () => {
    expect(formatResultCount(2850, 21)).toBe('2,850개 중 21개');
  });

  it('전체를 다 보여 줬거나 전체 수를 모르면 보여 준 수만 적는다', () => {
    expect(formatResultCount(5, 5)).toBe('5개');
    expect(formatResultCount(null, 21)).toBe('21개');
    expect(formatResultCount(3, 21)).toBe('21개');
  });
});

describe('describeChange', () => {
  it('오른 값은 방향과 크기로 나눈다', () => {
    expect(describeChange(12000)).toEqual({ direction: 'up', amount: '12,000' });
  });

  it('내린 값은 부호를 떼고 크기만 적는다', () => {
    expect(describeChange(-2000)).toEqual({ direction: 'down', amount: '2,000' });
    expect(describeChange(-1250000)).toEqual({ direction: 'down', amount: '1,250,000' });
  });

  it('변동이 없거나 모르면 적지 않는다', () => {
    expect(describeChange(0)).toBeNull();
    expect(describeChange(null)).toBeNull();
  });
});

describe('formatAttention', () => {
  it('갱신 지연과 수집 실패의 수를 함께 적는다', () => {
    expect(formatAttention(1, 1)).toBe('지연 1 · 실패 1');
    expect(formatAttention(12, 3)).toBe('지연 12 · 실패 3');
  });

  it('없는 쪽은 적지 않는다', () => {
    expect(formatAttention(2, 0)).toBe('지연 2');
    expect(formatAttention(0, 4)).toBe('실패 4');
  });

  it('둘 다 없으면 null', () => {
    expect(formatAttention(0, 0)).toBeNull();
  });
});

describe('formatMonthDay', () => {
  it('월과 일을 두 자리로 맞춰 점으로 잇는다', () => {
    expect(formatMonthDay(10, 2)).toBe('10.02');
    expect(formatMonthDay(1, 31)).toBe('01.31');
    expect(formatMonthDay(12, 1)).toBe('12.01');
  });
});

describe('formatLongDate', () => {
  it('읽어 줄 수 있게 연월일을 풀어 적는다', () => {
    expect(formatLongDate(2026, 10, 2)).toBe('2026년 10월 2일');
  });
});

describe('formatSpendingSummary', () => {
  it('구매가 있는 달만 1월부터 차례로 적는다', () => {
    const months = [0, 0, 189000, 0, 0, 248000, 0, 0, 399000, 259000, 744000, 0];
    expect(formatSpendingSummary(2026, months)).toBe(
      '2026년 월별 구매금액. 3월 189,000원, 6월 248,000원, 9월 399,000원, 10월 259,000원, 11월 744,000원',
    );
  });

  it('금액이 있는 달이 없으면 제목만 적는다. 0원으로 적은 구매가 있을 수 있어 없다고 하지 않는다', () => {
    expect(formatSpendingSummary(2025, new Array<number>(12).fill(0))).toBe('2025년 월별 구매금액');
  });
});

describe('formatDottedDate', () => {
  it('날짜의 줄표를 점으로 바꾼다', () => {
    expect(formatDottedDate('2026-10-02')).toBe('2026.10.02');
    expect(formatDottedDate('2000-01-01')).toBe('2000.01.01');
  });

  it('날짜 형식이 아니면 받은 글자 그대로 적는다', () => {
    expect(formatDottedDate('2026/10/02')).toBe('2026/10/02');
    expect(formatDottedDate('2026-10-02T04:00:00Z')).toBe('2026-10-02T04:00:00Z');
    expect(formatDottedDate('')).toBe('');
  });
});

describe('formatBackupSummary', () => {
  it('받은 날과 들어 있는 것의 수를 한 줄로 적는다', () => {
    // PC의 현지 시각으로 12월 10일 낮에 받은 백업.
    const exported = new Date(2026, 11, 10, 18, 0).toISOString();
    expect(
      formatBackupSummary({ exported_at: exported, items: 12, prices: 340, purchases: 9 }),
    ).toBe('2026.12.10 백업 · 상품 12 · 가격 기록 340 · 결제 9');
  });

  it('날짜는 PC의 현지 날짜다', () => {
    // 현지 시각으로 1월 5일 0시 30분. UTC로는 시간대에 따라 앞뒤 날일 수 있다.
    const exported = new Date(2026, 0, 5, 0, 30).toISOString();
    expect(formatBackupSummary({ exported_at: exported, items: 0, prices: 0, purchases: 0 })).toBe(
      '2026.01.05 백업 · 상품 0 · 가격 기록 0 · 결제 0',
    );
  });

  it('큰 수는 천 단위로 끊는다', () => {
    const exported = new Date(2026, 11, 10, 18, 0).toISOString();
    expect(
      formatBackupSummary({ exported_at: exported, items: 2000, prices: 123456, purchases: 1500 }),
    ).toBe('2026.12.10 백업 · 상품 2,000 · 가격 기록 123,456 · 결제 1,500');
  });

  it('받은 시각을 읽을 수 없으면 날짜 없이 적는다', () => {
    expect(formatBackupSummary({ exported_at: '', items: 1, prices: 2, purchases: 3 })).toBe(
      '백업 · 상품 1 · 가격 기록 2 · 결제 3',
    );
  });
});
