import { describe, expect, it } from 'vitest';
import { DATA_STATUS_LABELS, documentTitle } from './labels';

describe('documentTitle', () => {
  it('이름이 없으면 도구 이름만 적는다', () => {
    expect(documentTitle(null)).toBe('FigureVault');
  });

  it('화면 이름이나 상품명을 앞에 붙인다', () => {
    expect(documentTitle('통계')).toBe('통계 · FigureVault');
    expect(documentTitle('[예약판매] 상품명')).toBe('[예약판매] 상품명 · FigureVault');
  });
});

describe('DATA_STATUS_LABELS', () => {
  it('문제가 있는 상태에만 적을 말이 있다', () => {
    expect(DATA_STATUS_LABELS.stale).toBe('갱신 지연');
    expect(DATA_STATUS_LABELS.failed).toBe('수집 실패');
    expect(DATA_STATUS_LABELS.halted).toBe('수집 중지');
  });

  it('정상이거나 추적을 꺼 둔 상품에는 적지 않는다', () => {
    expect(DATA_STATUS_LABELS.ok).toBeNull();
    expect(DATA_STATUS_LABELS.untracked).toBeNull();
  });
});
