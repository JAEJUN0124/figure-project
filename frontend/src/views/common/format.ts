// 화면 표시용 문자열을 만드는 순수 함수.

import type { BackupSummary } from '../../models/types';

const priceFormat = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 0 });

const exactTimeFormat = new Intl.DateTimeFormat('ko-KR', {
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** 32900 → `32,900`. 단위(원)는 화면에서 따로 붙인다. */
export function formatAmount(price: number): string {
  return priceFormat.format(price);
}

/**
 * 검색 결과 수. 샵의 전체 결과가 보여 준 것보다 많으면 `2,850개 중 21개`, 아니면 `5개`.
 * 전체 수를 모르면(null) 보여 준 수만 적는다.
 */
export function formatResultCount(total: number | null, shown: number): string {
  if (total !== null && total > shown) {
    return `${formatAmount(total)}개 중 ${formatAmount(shown)}개`;
  }
  return `${formatAmount(shown)}개`;
}

/**
 * 등록 때 대비 변동을 적을 조각으로 나눈다: 방향과 크기(`12,000`).
 * 변동이 없거나 모르면 적지 않는다(null).
 */
export function describeChange(
  change: number | null,
): { direction: 'up' | 'down'; amount: string } | null {
  if (change === null || change === 0) {
    return null;
  }
  return { direction: change > 0 ? 'up' : 'down', amount: formatAmount(Math.abs(change)) };
}

/**
 * 수집 구역의 `확인 필요`: `지연 1 · 실패 1`. 없는 쪽은 적지 않고, 둘 다 없으면 null.
 */
export function formatAttention(staleCount: number, failedCount: number): string | null {
  const parts: string[] = [];
  if (staleCount > 0) {
    parts.push(`지연 ${formatAmount(staleCount)}`);
  }
  if (failedCount > 0) {
    parts.push(`실패 ${formatAmount(failedCount)}`);
  }
  return parts.length === 0 ? null : parts.join(' · ');
}

function parseTime(iso: string): number | null {
  const time = Date.parse(iso);
  return Number.isNaN(time) ? null : time;
}

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

/** 그 시각이 속한 날의 0시(PC의 현지 시각). */
function startOfDay(time: number): number {
  const date = new Date(time);
  date.setHours(0, 0, 0, 0);
  return date.getTime();
}

/**
 * 지난 시간을 `3시간 전`처럼 적는다. 하루가 넘으면 달력 날짜로 세어 `어제`, `3일 전`으로 적고,
 * 30일부터는 날짜(`2026.10.01`)로 적는다. 읽을 수 없는 값이면 null.
 */
export function formatRelativeTime(iso: string, now: number): string | null {
  const time = parseTime(iso);
  if (time === null) {
    return null;
  }
  const elapsed = now - time;
  if (elapsed < MINUTE) {
    // PC 시계가 조금 어긋나 미래로 보이는 값도 여기로 온다.
    return '방금';
  }
  if (elapsed < HOUR) {
    return `${Math.floor(elapsed / MINUTE)}분 전`;
  }
  // 서머타임으로 하루가 23시간이나 25시간인 날이 있어 반올림한다.
  const days = Math.round((startOfDay(now) - startOfDay(time)) / DAY);
  // 25시간인 날에는 24시간이 지나도 같은 날짜일 수 있다.
  if (elapsed < DAY || days < 1) {
    return `${Math.floor(elapsed / HOUR)}시간 전`;
  }
  if (days === 1) {
    return '어제';
  }
  if (days < 30) {
    return `${days}일 전`;
  }
  return dottedLocalDate(time);
}

/** 그 시각의 날짜(PC의 현지 날짜)를 `2026.10.01`처럼 적는다. */
function dottedLocalDate(time: number): string {
  const date = new Date(time);
  return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())}`;
}

/** 결제 기록의 낸 날: `2026-10-02` → `2026.10.02`. 그 형식이 아니면 받은 글자 그대로 적는다. */
export function formatDottedDate(date: string): string {
  return /^\d{4}-\d{2}-\d{2}$/.test(date) ? date.replaceAll('-', '.') : date;
}

/**
 * 되돌리기 전에 보여 주는 백업 파일의 내용: `2026.12.10 백업 · 상품 12 · 가격 기록 340 · 결제 9`.
 * 날짜는 백업을 받은 시각의 PC 현지 날짜다. 시각을 읽을 수 없으면 날짜 없이 `백업`으로 시작한다.
 */
export function formatBackupSummary(summary: BackupSummary): string {
  const time = parseTime(summary.exported_at);
  return [
    time === null ? '백업' : `${dottedLocalDate(time)} 백업`,
    `상품 ${formatAmount(summary.items)}`,
    `가격 기록 ${formatAmount(summary.prices)}`,
    `결제 ${formatAmount(summary.purchases)}`,
  ].join(' · ');
}

/** 마우스를 올렸을 때 보여 줄 정확한 시각(PC의 현지 시각). 읽을 수 없는 값이면 null. */
export function formatExactTime(iso: string): string | null {
  const time = parseTime(iso);
  return time === null ? null : exactTimeFormat.format(time);
}

/** 그래프 가로축의 날짜: `10.02`. */
export function formatMonthDay(month: number, day: number): string {
  return `${pad(month)}.${pad(day)}`;
}

/** 화면 읽기 프로그램에 읽어 줄 날짜: `2026년 10월 2일`. */
export function formatLongDate(year: number, month: number, day: number): string {
  return `${year}년 ${month}월 ${day}일`;
}

/**
 * 월별 지출 그래프를 글로 옮긴 것: `2026년 월별 구매금액. 3월 189,000원, 6월 248,000원`.
 * 낸 돈이 있는 달만 1월부터 차례로 적는다. `months`는 1월부터 12월까지 낸 돈이다.
 * 금액이 있는 달이 없으면 제목만 적는다. 그런 해는 그래프를 그리지 않으므로 화면에서는 쓰이지 않는다.
 */
export function formatSpendingSummary(year: number, months: readonly number[]): string {
  const parts: string[] = [];
  months.forEach((amount, index) => {
    if (amount > 0) {
      parts.push(`${index + 1}월 ${formatAmount(amount)}원`);
    }
  });
  const title = `${year}년 월별 구매금액`;
  return parts.length === 0 ? title : `${title}. ${parts.join(', ')}`;
}
