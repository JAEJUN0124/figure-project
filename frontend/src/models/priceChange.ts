// 가격 변동. 서버는 등록 때와 7일 전, 지금의 가격과 품절 여부만 주고, 차이와 종류는 화면이 계산한다
// (docs/screens.md 4.2, docs/api.md 2.1).

import type { Item } from './types';

/** 앞선 가격에서 지금 가격까지의 변동. 올랐으면 양수, 내렸으면 음수다. 어느 한쪽을 모르면 null. */
function changeBetween(before: number | null, now: number | null): number | null {
  return before === null || now === null ? null : now - before;
}

/**
 * 등록 때 대비 변동(`price - first_price`). 올랐으면 양수, 내렸으면 음수다.
 * 지금 가격이나 등록 때의 가격을 모르면 null. 목록과 상세 화면은 늘 이 기준으로 적는다.
 */
export function priceChange(item: Pick<Item, 'price' | 'first_price'>): number | null {
  return changeBetween(item.first_price, item.price);
}

/** 통계 화면의 가격 변동 구역에서 고르는 비교 기준: 등록 때, 7일 전. */
export const CHANGE_BASES = ['first', 'week'] as const;

export type ChangeBasis = (typeof CHANGE_BASES)[number];

/** 가격 변동을 따지는 데 쓰는 상품의 값. */
export type ChangeSource = Pick<
  Item,
  'price' | 'sold_out' | 'first_price' | 'first_sold_out' | 'week_ago_price' | 'week_ago_sold_out'
>;

/** 고른 기준 시점의 가격과 품절 여부. */
function basisValues(
  item: ChangeSource,
  basis: ChangeBasis,
): { price: number | null; soldOut: boolean | null } {
  return basis === 'first'
    ? { price: item.first_price, soldOut: item.first_sold_out }
    : { price: item.week_ago_price, soldOut: item.week_ago_sold_out };
}

/**
 * 고른 기준 대비 변동: `price - first_price` 또는 `price - week_ago_price`.
 * 올랐으면 양수, 내렸으면 음수다. 어느 한쪽 가격을 모르면 null.
 */
export function priceChangeSince(item: ChangeSource, basis: ChangeBasis): number | null {
  return changeBetween(basisValues(item, basis).price, item.price);
}

/** 통계 화면의 가격 변동 구역에서 고르는 것. */
export const CHANGE_FILTERS = ['all', 'down', 'up', 'soldout', 'restock'] as const;

export type ChangeFilter = (typeof CHANGE_FILTERS)[number];

/** 변동의 종류. `all`은 종류가 아니라 넷 중 어느 하나에라도 드는 것이다. */
export type ChangeKind = Exclude<ChangeFilter, 'all'>;

const CHANGE_KINDS: readonly ChangeKind[] = ['down', 'up', 'soldout', 'restock'];

/**
 * 상품이 고른 기준에서 어느 종류에 드는지.
 *
 * - 등록 때 기준
 *   - 내림·오름: 현재가가 등록 때의 가격과 다름
 *   - 품절: 지금 품절
 *   - 재입고: 등록 때는 품절이었고 지금은 아님
 * - 7일 전 기준
 *   - 내림·오름: 현재가가 7일 전의 가격과 다름
 *   - 품절: 7일 전에는 품절이 아니었고 지금 품절
 *   - 재입고: 7일 전에는 품절이었고 지금은 아님
 *
 * 품절이면서 가격도 바뀐 상품은 `soldout`과 `down`·`up` 양쪽에 든다.
 * 7일 전에도 품절이었고 지금도 품절인 상품은 `7일 전` 기준의 `soldout`에 들지 않는다.
 */
export function changeKinds(item: ChangeSource, basis: ChangeBasis): Record<ChangeKind, boolean> {
  const change = priceChangeSince(item, basis) ?? 0;
  const soldOutNow = item.sold_out === true;
  const soldOutBefore = basisValues(item, basis).soldOut === true;
  return {
    down: change < 0,
    up: change > 0,
    soldout: basis === 'first' ? soldOutNow : soldOutNow && !soldOutBefore,
    restock: soldOutBefore && !soldOutNow,
  };
}

/**
 * 상품이 고른 기준에서 고른 것에 해당하는지. `all`은 어느 종류에라도 드는 상품이다.
 * 서버는 두 기준 가운데 어느 하나에서라도 바뀐 상품을 모두 주므로, 고른 기준에서는
 * 아무 종류에도 들지 않는 상품이 섞여 있다. 그런 상품은 `all`에도 들지 않는다.
 */
export function matchesChangeFilter(
  item: ChangeSource,
  filter: ChangeFilter,
  basis: ChangeBasis,
): boolean {
  const kinds = changeKinds(item, basis);
  return filter === 'all' ? CHANGE_KINDS.some((kind) => kinds[kind]) : kinds[filter];
}

/** 고르기마다 해당하는 상품의 수. */
export function countChanges(
  items: readonly ChangeSource[],
  basis: ChangeBasis,
): Record<ChangeFilter, number> {
  const counts: Record<ChangeFilter, number> = { all: 0, down: 0, up: 0, soldout: 0, restock: 0 };
  for (const item of items) {
    for (const filter of CHANGE_FILTERS) {
      if (matchesChangeFilter(item, filter, basis)) {
        counts[filter] += 1;
      }
    }
  }
  return counts;
}
