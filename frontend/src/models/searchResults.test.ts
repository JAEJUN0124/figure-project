import { describe, expect, it } from 'vitest';
import { markRegistered } from './searchResults';
import type { SearchHit, SearchResults } from './types';

function hit(productNo: number, registered: boolean): SearchHit {
  return {
    product_no: productNo,
    name: `상품 ${productNo}`,
    image_url: null,
    price: 79800,
    shop_url: `https://maniahouse.co.kr/product/detail.html?product_no=${productNo}`,
    registered,
  };
}

const SEARCH: SearchResults = {
  keyword: '미쿠',
  total: 3,
  results: [hit(1, false), hit(2, true), hit(3, false)],
};

const flags = (search: SearchResults | null) => search?.results.map((row) => row.registered);

describe('markRegistered', () => {
  it('등록한 상품의 줄을 등록됨으로 바꾼다', () => {
    expect(flags(markRegistered(SEARCH, 1, true))).toEqual([true, true, false]);
  });

  it('지운 상품의 줄을 다시 등록할 수 있게 푼다', () => {
    expect(flags(markRegistered(SEARCH, 2, false))).toEqual([false, false, false]);
  });

  it('다른 줄과 결과의 나머지 값은 그대로 둔다', () => {
    const marked = markRegistered(SEARCH, 3, true);
    expect(marked?.keyword).toBe('미쿠');
    expect(marked?.total).toBe(3);
    expect(marked?.results[0]).toBe(SEARCH.results[0]);
    expect(marked?.results[2]).toEqual({ ...SEARCH.results[2], registered: true });
  });

  it('받은 결과를 바꾸지 않는다', () => {
    markRegistered(SEARCH, 1, true);
    expect(flags(SEARCH)).toEqual([false, true, false]);
  });

  it('결과에 없는 상품이면 받은 것을 그대로 돌려준다', () => {
    expect(markRegistered(SEARCH, 9, true)).toBe(SEARCH);
    expect(markRegistered(SEARCH, 9, false)).toBe(SEARCH);
  });

  it('이미 그 상태인 줄이면 받은 것을 그대로 돌려준다', () => {
    expect(markRegistered(SEARCH, 2, true)).toBe(SEARCH);
    expect(markRegistered(SEARCH, 1, false)).toBe(SEARCH);
  });

  it('결과가 닫혀 있으면 null', () => {
    expect(markRegistered(null, 1, true)).toBeNull();
    expect(markRegistered(null, 1, false)).toBeNull();
  });
});
