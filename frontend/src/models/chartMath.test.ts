import { describe, expect, it } from 'vitest';
import { amountTextWidth, roundCoord } from './chartMath';

describe('roundCoord', () => {
  it('소수 첫째 자리로 반올림한다', () => {
    expect(roundCoord(331.0819)).toBe(331.1);
    expect(roundCoord(618.9508)).toBe(619);
    expect(roundCoord(56)).toBe(56);
  });
});

describe('amountTextWidth', () => {
  it('숫자와 쉼표의 수로 너비를 어림한다', () => {
    // 300,000: 숫자 여섯, 쉼표 하나.
    expect(amountTextWidth(300000, 7, 3.5)).toBe(45.5);
    // 1,200,000: 숫자 일곱, 쉼표 둘.
    expect(amountTextWidth(1200000, 7, 3.5)).toBe(56);
    expect(amountTextWidth(900, 7, 3.5)).toBe(21);
    expect(amountTextWidth(0, 7, 3.5)).toBe(7);
  });

  it('글자 크기에 맞춘 너비를 받아 쓴다', () => {
    expect(amountTextWidth(744000, 7.4, 3.8)).toBeCloseTo(48.2);
  });
});
