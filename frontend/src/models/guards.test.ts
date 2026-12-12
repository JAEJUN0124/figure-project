import { describe, expect, it } from 'vitest';
import { isBoolean, isNullable, isNumber, isRecord, isString } from './guards';

describe('isRecord', () => {
  it('객체만 받는다. 배열과 null은 아니다', () => {
    expect(isRecord({})).toBe(true);
    expect(isRecord({ a: 1 })).toBe(true);
    expect(isRecord([])).toBe(false);
    expect(isRecord(null)).toBe(false);
    expect(isRecord('text')).toBe(false);
    expect(isRecord(undefined)).toBe(false);
  });
});

describe('isNumber', () => {
  it('유한한 수만 받는다', () => {
    expect(isNumber(0)).toBe(true);
    expect(isNumber(-2000)).toBe(true);
    expect(isNumber(Number.NaN)).toBe(false);
    expect(isNumber(Number.POSITIVE_INFINITY)).toBe(false);
    expect(isNumber('1')).toBe(false);
    expect(isNumber(null)).toBe(false);
  });
});

describe('isString, isBoolean', () => {
  it('자료형이 맞는 값만 받는다', () => {
    expect(isString('')).toBe(true);
    expect(isString(0)).toBe(false);
    expect(isBoolean(false)).toBe(true);
    expect(isBoolean(0)).toBe(false);
    expect(isBoolean('false')).toBe(false);
  });
});

describe('isNullable', () => {
  it('맞는 값이거나 null이면 받는다. 빠진 값(undefined)은 받지 않는다', () => {
    expect(isNullable(null, isNumber)).toBe(true);
    expect(isNullable(32900, isNumber)).toBe(true);
    expect(isNullable('32900', isNumber)).toBe(false);
    expect(isNullable(undefined, isNumber)).toBe(false);
  });
});
