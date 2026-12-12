import { describe, expect, it } from 'vitest';
import { CHANGE_FILTERS, countChanges, matchesChangeFilter, priceChange } from './priceChange';

const up = { price: 320000, first_price: 308000, sold_out: false };
const down = { price: 32900, first_price: 34900, sold_out: false };
const soldOut = { price: 499000, first_price: 499000, sold_out: true };
const soldOutDown = { price: 79800, first_price: 89800, sold_out: true };

describe('priceChange', () => {
  it('지금 가격에서 등록 때의 가격을 뺀다', () => {
    expect(priceChange(up)).toBe(12000);
    expect(priceChange(down)).toBe(-2000);
    expect(priceChange(soldOut)).toBe(0);
  });

  it('어느 한쪽을 모르면 null', () => {
    expect(priceChange({ price: null, first_price: 34900 })).toBeNull();
    expect(priceChange({ price: 32900, first_price: null })).toBeNull();
  });
});

describe('matchesChangeFilter', () => {
  it('전체에는 모두 든다', () => {
    for (const item of [up, down, soldOut, soldOutDown]) {
      expect(matchesChangeFilter(item, 'all')).toBe(true);
    }
  });

  it('내림과 오름은 변동의 방향으로 가른다', () => {
    expect(matchesChangeFilter(down, 'down')).toBe(true);
    expect(matchesChangeFilter(down, 'up')).toBe(false);
    expect(matchesChangeFilter(up, 'up')).toBe(true);
    expect(matchesChangeFilter(up, 'down')).toBe(false);
  });

  it('가격이 그대로인 품절 상품은 품절에만 든다', () => {
    expect(matchesChangeFilter(soldOut, 'soldout')).toBe(true);
    expect(matchesChangeFilter(soldOut, 'down')).toBe(false);
    expect(matchesChangeFilter(soldOut, 'up')).toBe(false);
  });

  it('품절이면서 가격도 바뀐 상품은 양쪽에 든다', () => {
    expect(matchesChangeFilter(soldOutDown, 'soldout')).toBe(true);
    expect(matchesChangeFilter(soldOutDown, 'down')).toBe(true);
  });

  it('품절 여부를 모르는 상품은 품절에 들지 않는다', () => {
    expect(matchesChangeFilter({ ...up, sold_out: null }, 'soldout')).toBe(false);
  });
});

describe('countChanges', () => {
  it('고르기마다 해당하는 상품을 센다', () => {
    expect(countChanges([up, down, soldOut, soldOutDown, up])).toEqual({
      all: 5,
      down: 2,
      up: 2,
      soldout: 2,
    });
  });

  it('상품이 없으면 모두 0', () => {
    const counts = countChanges([]);
    for (const filter of CHANGE_FILTERS) {
      expect(counts[filter]).toBe(0);
    }
  });
});
