// 펼쳐 둔 샵 검색 결과의 `등록됨` 표시를 고치는 순수 함수.
// 결과는 검색할 때의 것이라, 그 뒤에 등록하거나 지운 상품은 화면이 직접 맞춘다.

import type { SearchResults } from './types';

/**
 * 검색 결과에서 그 상품 번호의 줄을 등록한 것(`registered`가 true) 또는 등록하지 않은 것으로 바꾼다.
 * 결과가 닫혀 있거나(null) 바꿀 줄이 없으면 받은 것을 그대로 돌려준다.
 */
export function markRegistered(
  search: SearchResults | null,
  productNo: number,
  registered: boolean,
): SearchResults | null {
  const stale = (hit: SearchResults['results'][number]) =>
    hit.product_no === productNo && hit.registered !== registered;
  if (search === null || !search.results.some(stale)) {
    return search;
  }
  return {
    ...search,
    results: search.results.map((hit) => (stale(hit) ? { ...hit, registered } : hit)),
  };
}
