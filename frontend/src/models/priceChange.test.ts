import { describe, expect, it } from 'vitest';
import {
  CHANGE_FILTERS,
  changeKinds,
  countChanges,
  matchesChangeFilter,
  priceChange,
  priceChangeSince,
  type ChangeSource,
} from './priceChange';

/** 등록 때도 7일 전에도 지금도 349,000원이고 품절이 아닌 상품. 바뀐 것이 없다. */
const SAME: ChangeSource = {
  price: 349000,
  sold_out: false,
  first_price: 349000,
  first_sold_out: false,
  week_ago_price: 349000,
  week_ago_sold_out: false,
};

const item = (changes: Partial<ChangeSource>): ChangeSource => ({ ...SAME, ...changes });

const NONE = { down: false, up: false, soldout: false, restock: false };

describe('priceChange', () => {
  it('지금 가격에서 등록 때의 가격을 뺀다', () => {
    expect(priceChange({ price: 320000, first_price: 308000 })).toBe(12000);
    expect(priceChange({ price: 32900, first_price: 34900 })).toBe(-2000);
    expect(priceChange({ price: 499000, first_price: 499000 })).toBe(0);
  });

  it('어느 한쪽을 모르면 null', () => {
    expect(priceChange({ price: null, first_price: 34900 })).toBeNull();
    expect(priceChange({ price: 32900, first_price: null })).toBeNull();
  });
});

describe('priceChangeSince', () => {
  const moved = item({ price: 332900, first_price: 349000, week_ago_price: 344900 });

  it('등록 때 기준은 등록 때의 가격을 뺀다', () => {
    expect(priceChangeSince(moved, 'first')).toBe(-16100);
  });

  it('7일 전 기준은 7일 전의 가격을 뺀다', () => {
    expect(priceChangeSince(moved, 'week')).toBe(-12000);
  });

  it('고른 기준의 가격이나 지금 가격을 모르면 null', () => {
    expect(priceChangeSince(item({ week_ago_price: null }), 'week')).toBeNull();
    expect(priceChangeSince(item({ week_ago_price: null }), 'first')).toBe(0);
    expect(priceChangeSince(item({ first_price: null }), 'first')).toBeNull();
    expect(priceChangeSince(item({ price: null }), 'first')).toBeNull();
    expect(priceChangeSince(item({ price: null }), 'week')).toBeNull();
  });
});

describe('changeKinds: 등록 때 기준', () => {
  it('바뀐 것이 없으면 어느 종류에도 들지 않는다', () => {
    expect(changeKinds(SAME, 'first')).toEqual(NONE);
  });

  it('내림과 오름은 현재가가 등록 때의 가격과 다른 방향으로 가른다', () => {
    expect(changeKinds(item({ price: 332900 }), 'first')).toEqual({ ...NONE, down: true });
    expect(changeKinds(item({ price: 359000 }), 'first')).toEqual({ ...NONE, up: true });
  });

  it('7일 전과만 다른 가격은 등록 때 기준의 내림·오름이 아니다', () => {
    expect(changeKinds(item({ week_ago_price: 359000 }), 'first')).toEqual(NONE);
  });

  it('지금 품절이면 품절이다. 등록 때부터 품절이었어도 같다', () => {
    expect(changeKinds(item({ sold_out: true }), 'first')).toEqual({ ...NONE, soldout: true });
    expect(changeKinds(item({ sold_out: true, first_sold_out: true }), 'first')).toEqual({
      ...NONE,
      soldout: true,
    });
  });

  it('등록 때는 품절이었고 지금은 아니면 재입고다', () => {
    expect(changeKinds(item({ first_sold_out: true }), 'first')).toEqual({
      ...NONE,
      restock: true,
    });
  });

  it('7일 전에만 품절이었던 상품은 등록 때 기준의 재입고가 아니다', () => {
    expect(changeKinds(item({ week_ago_sold_out: true }), 'first')).toEqual(NONE);
  });

  it('품절이면서 가격도 바뀐 상품은 양쪽에 든다', () => {
    expect(changeKinds(item({ price: 339000, sold_out: true }), 'first')).toEqual({
      ...NONE,
      down: true,
      soldout: true,
    });
  });

  it('재입고이면서 가격이 오른 상품은 양쪽에 든다', () => {
    expect(changeKinds(item({ price: 359000, first_sold_out: true }), 'first')).toEqual({
      ...NONE,
      up: true,
      restock: true,
    });
  });
});

describe('changeKinds: 7일 전 기준', () => {
  it('바뀐 것이 없으면 어느 종류에도 들지 않는다', () => {
    expect(changeKinds(SAME, 'week')).toEqual(NONE);
  });

  it('내림과 오름은 현재가가 7일 전의 가격과 다른 방향으로 가른다', () => {
    expect(changeKinds(item({ week_ago_price: 361000 }), 'week')).toEqual({ ...NONE, down: true });
    expect(changeKinds(item({ week_ago_price: 344000 }), 'week')).toEqual({ ...NONE, up: true });
  });

  it('등록 때와만 다른 가격은 7일 전 기준의 내림·오름이 아니다', () => {
    expect(changeKinds(item({ first_price: 399000 }), 'week')).toEqual(NONE);
  });

  it('7일 전에는 품절이 아니었고 지금 품절이면 품절이다', () => {
    expect(changeKinds(item({ sold_out: true }), 'week')).toEqual({ ...NONE, soldout: true });
  });

  it('7일 전에도 품절이었고 지금도 품절이면 나오지 않는다', () => {
    expect(changeKinds(item({ sold_out: true, week_ago_sold_out: true }), 'week')).toEqual(NONE);
  });

  it('7일 전에도 지금도 품절이지만 가격이 바뀌었으면 내림·오름에만 든다', () => {
    expect(
      changeKinds(item({ price: 339000, sold_out: true, week_ago_sold_out: true }), 'week'),
    ).toEqual({ ...NONE, down: true });
  });

  it('7일 전에는 품절이었고 지금은 아니면 재입고다', () => {
    expect(changeKinds(item({ week_ago_sold_out: true }), 'week')).toEqual({
      ...NONE,
      restock: true,
    });
  });

  it('등록 때만 품절이었던 상품은 7일 전 기준의 재입고가 아니다', () => {
    expect(changeKinds(item({ first_sold_out: true }), 'week')).toEqual(NONE);
  });
});

describe('changeKinds: 모르는 값', () => {
  it('품절 여부를 모르는 상품은 품절에 들지 않는다', () => {
    expect(changeKinds(item({ sold_out: null }), 'first').soldout).toBe(false);
    expect(changeKinds(item({ sold_out: null }), 'week').soldout).toBe(false);
  });

  it('기준 시점의 품절 여부를 모르면 재입고에 들지 않는다', () => {
    expect(changeKinds(item({ first_sold_out: null }), 'first').restock).toBe(false);
    expect(changeKinds(item({ week_ago_sold_out: null }), 'week').restock).toBe(false);
  });

  it('가격을 모르면 내림·오름에 들지 않는다', () => {
    expect(changeKinds(item({ price: null }), 'first')).toEqual(NONE);
    expect(changeKinds(item({ week_ago_price: null }), 'week')).toEqual(NONE);
  });
});

describe('matchesChangeFilter', () => {
  const down = item({ price: 332900 });
  const soldOutDown = item({ price: 339000, sold_out: true });
  const restocked = item({ first_sold_out: true, week_ago_sold_out: true });

  it('종류마다 그 종류에 드는 상품만 맞는다', () => {
    expect(matchesChangeFilter(down, 'down', 'first')).toBe(true);
    expect(matchesChangeFilter(down, 'up', 'first')).toBe(false);
    expect(matchesChangeFilter(soldOutDown, 'soldout', 'first')).toBe(true);
    expect(matchesChangeFilter(soldOutDown, 'down', 'first')).toBe(true);
    expect(matchesChangeFilter(restocked, 'restock', 'week')).toBe(true);
    expect(matchesChangeFilter(restocked, 'soldout', 'week')).toBe(false);
  });

  it('전체에는 어느 종류에라도 드는 상품이 든다', () => {
    for (const changed of [down, soldOutDown, restocked]) {
      expect(matchesChangeFilter(changed, 'all', 'first')).toBe(true);
    }
  });

  it('고른 기준에서 바뀐 것이 없는 상품은 전체에도 들지 않는다', () => {
    // 등록 때보다는 내렸지만 7일 전과는 같다. 서버는 이런 상품도 함께 준다.
    const onlySinceFirst = item({ price: 332900, week_ago_price: 332900 });
    expect(matchesChangeFilter(onlySinceFirst, 'all', 'first')).toBe(true);
    expect(matchesChangeFilter(onlySinceFirst, 'all', 'week')).toBe(false);

    // 7일 전보다는 올랐지만 등록 때와는 같다.
    const onlySinceWeek = item({ week_ago_price: 339000 });
    expect(matchesChangeFilter(onlySinceWeek, 'all', 'week')).toBe(true);
    expect(matchesChangeFilter(onlySinceWeek, 'all', 'first')).toBe(false);
  });
});

describe('countChanges', () => {
  const items = [
    // 등록 때보다 16,100원, 7일 전보다 12,000원 내렸다.
    item({ price: 332900, week_ago_price: 344900 }),
    // 등록 때보다 5,000원 올랐고 7일 전과는 같다.
    item({ price: 189000, first_price: 184000, week_ago_price: 189000 }),
    // 7일 사이에 품절이 됐다.
    item({ sold_out: true }),
    // 등록 때부터 품절이다.
    item({ sold_out: true, first_sold_out: true, week_ago_sold_out: true }),
    // 등록 때와 7일 전에는 품절이었고 지금은 풀렸다.
    item({ first_sold_out: true, week_ago_sold_out: true }),
  ];

  it('등록 때 기준으로 고르기마다 해당하는 상품을 센다', () => {
    expect(countChanges(items, 'first')).toEqual({
      all: 5,
      down: 1,
      up: 1,
      soldout: 2,
      restock: 1,
    });
  });

  it('7일 전 기준으로 고르기마다 해당하는 상품을 센다', () => {
    expect(countChanges(items, 'week')).toEqual({
      all: 3,
      down: 1,
      up: 0,
      soldout: 1,
      restock: 1,
    });
  });

  it('상품이 없으면 모두 0', () => {
    const counts = countChanges([], 'first');
    for (const filter of CHANGE_FILTERS) {
      expect(counts[filter]).toBe(0);
    }
  });
});
