// 목록 화면에서 등록한 상품을 고르고, 찾고, 줄 세우는 순수 함수 (docs/screens.md 2.3).
// 이미 받아 둔 상품만 다룬다. 서버나 샵에는 요청을 보내지 않는다.

import { priceChange } from './priceChange';
import { ITEM_STATUSES, type Item, type ItemStatus } from './types';

/** 상태 고르기의 값. */
export type StatusFilter = 'all' | ItemStatus;

export const STATUS_FILTERS: readonly StatusFilter[] = ['all', ...ITEM_STATUSES];

/**
 * 정렬.
 * - recent: 최근에 등록한 상품이 위 (처음 값)
 * - name: 이름의 가나다순
 * - price_high, price_low: 현재가가 높은 것, 낮은 것이 위
 * - drop: 등록 때보다 많이 내린 것이 위
 */
export const LIST_SORTS = ['recent', 'name', 'price_high', 'price_low', 'drop'] as const;

export type ListSort = (typeof LIST_SORTS)[number];

/** 이름을 견줄 때 쓰는 모양: 대소문자와 빈칸을 가리지 않는다. 전각 글자는 보통 글자로 본다. */
function findKey(text: string): string {
  return text.normalize('NFKC').toLowerCase().replace(/\s+/g, '');
}

/**
 * 찾는 말로 상품명을 가리는 함수를 만든다. 찾는 말이 비어 있으면(빈칸뿐이어도) 모든 이름이 맞는다.
 * 찾는 말은 한 번만 다듬어 두고 이름마다 다시 쓴다.
 */
export function findMatcher(find: string): (name: string) => boolean {
  const key = findKey(find);
  return key === '' ? () => true : (name) => findKey(name).includes(key);
}

/** 상품명에 찾는 말이 들어 있는지. */
export function matchesFind(name: string, find: string): boolean {
  return findMatcher(find)(name);
}

/** 찾는 말이 이름에 든 상품만 남긴 새 배열. 순서는 그대로다. */
export function findItems<T extends Pick<Item, 'name'>>(items: readonly T[], find: string): T[] {
  const matches = findMatcher(find);
  return items.filter((item) => matches(item.name));
}

/** 상태별 상품 수. `all`은 전체다. */
export function countByStatus(
  items: readonly Pick<Item, 'status'>[],
): Record<StatusFilter, number> {
  const counts: Record<StatusFilter, number> = {
    all: items.length,
    wishlist: 0,
    reserved: 0,
    owned: 0,
  };
  for (const item of items) {
    counts[item.status] += 1;
  }
  return counts;
}

const nameOrder = new Intl.Collator('ko', { numeric: true });

type Sortable = Pick<Item, 'name' | 'price' | 'first_price'>;

/** 가격을 아는 상품이 먼저다. 둘 다 알면 `order`로 견준다. */
function comparePrice(a: Sortable, b: Sortable, order: (a: number, b: number) => number): number {
  if (a.price === null || b.price === null) {
    return Number(a.price === null) - Number(b.price === null);
  }
  return order(a.price, b.price);
}

/** 등록 때보다 내린 금액. 내리지 않았거나 가격을 모르면 0. */
function dropAmount(item: Sortable): number {
  return Math.max(0, -(priceChange(item) ?? 0));
}

/**
 * 상품을 고른 정렬대로 줄 세운 새 배열. `items`는 최근에 등록한 상품이 앞에 온 순서여야 한다
 * (서버가 그렇게 준다).
 * - 값이 같으면 최근에 등록한 것이 위다.
 * - 가격을 모르는 상품은 가격으로 정렬할 때 맨 아래에 둔다.
 * - `drop`에서 내리지 않은 상품은 내린 상품 아래에 최근 등록순으로 놓는다.
 */
export function sortItems<T extends Sortable>(items: readonly T[], sort: ListSort): T[] {
  const sorted = [...items];
  // 정렬은 값이 같은 것의 순서를 바꾸지 않으므로, 견준 값이 같으면 최근 등록순이 그대로 남는다.
  switch (sort) {
    case 'recent':
      break;
    case 'name':
      sorted.sort((a, b) => nameOrder.compare(a.name, b.name));
      break;
    case 'price_high':
      sorted.sort((a, b) => comparePrice(a, b, (x, y) => y - x));
      break;
    case 'price_low':
      sorted.sort((a, b) => comparePrice(a, b, (x, y) => x - y));
      break;
    case 'drop':
      sorted.sort((a, b) => dropAmount(b) - dropAmount(a));
      break;
  }
  return sorted;
}

/** 목록에 보여 줄 것을 정하는 값: 고른 상태, 찾는 말, 정렬. */
export interface ListChoice {
  status: StatusFilter;
  find: string;
  sort: ListSort;
}

export interface ListView<T> {
  /** 상태 고르기 옆에 붙이는 수. 찾는 동안에는 찾은 것만 센다. */
  counts: Record<StatusFilter, number>;
  /** 찾는 말에 맞는 상품이 하나도 없다. 등록한 상품이 없을 때는 false다. */
  nothingFound: boolean;
  /** 보여 줄 상품: 찾는 말과 고른 상태에 맞는 것을 고른 정렬대로. */
  visible: T[];
}

/** 등록한 상품 전체에서 목록에 보여 줄 것을 만든다. */
export function buildListView<T extends Sortable & Pick<Item, 'status'>>(
  items: readonly T[],
  choice: ListChoice,
): ListView<T> {
  const found = findItems(items, choice.find);
  const inStatus =
    choice.status === 'all' ? found : found.filter((item) => item.status === choice.status);
  return {
    counts: countByStatus(found),
    nothingFound: items.length > 0 && found.length === 0,
    visible: sortItems(inStatus, choice.sort),
  };
}
