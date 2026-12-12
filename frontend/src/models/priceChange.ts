// 등록 때 대비 가격 변동. 서버는 등록 때의 가격과 지금 가격만 주고, 차이는 화면이 계산한다.

import type { Item } from './types';

/**
 * 등록 때 대비 변동(`price - first_price`). 올랐으면 양수, 내렸으면 음수다.
 * 지금 가격이나 등록 때의 가격을 모르면 null.
 */
export function priceChange(item: Pick<Item, 'price' | 'first_price'>): number | null {
  if (item.price === null || item.first_price === null) {
    return null;
  }
  return item.price - item.first_price;
}

/** 통계 화면의 가격 변동 구역에서 고르는 것. */
export const CHANGE_FILTERS = ['all', 'down', 'up', 'soldout'] as const;

export type ChangeFilter = (typeof CHANGE_FILTERS)[number];

/** 품절이면서 가격도 바뀐 상품은 `soldout`과 `down`·`up` 양쪽에 든다. */
export function matchesChangeFilter(
  item: Pick<Item, 'price' | 'first_price' | 'sold_out'>,
  filter: ChangeFilter,
): boolean {
  switch (filter) {
    case 'all':
      return true;
    case 'down':
      return (priceChange(item) ?? 0) < 0;
    case 'up':
      return (priceChange(item) ?? 0) > 0;
    case 'soldout':
      return item.sold_out === true;
  }
}

export function countChanges(
  items: readonly Pick<Item, 'price' | 'first_price' | 'sold_out'>[],
): Record<ChangeFilter, number> {
  const counts: Record<ChangeFilter, number> = { all: 0, down: 0, up: 0, soldout: 0 };
  for (const item of items) {
    for (const filter of CHANGE_FILTERS) {
      if (matchesChangeFilter(item, filter)) {
        counts[filter] += 1;
      }
    }
  }
  return counts;
}
