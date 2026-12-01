import { describe, expect, it } from 'vitest';
import { classifyInput, normalizeKeyword } from './registerInput';

describe('classifyInput', () => {
  it.each(['', '   ', '\n\t'])('빈 값(%j)은 empty', (value) => {
    expect(classifyInput(value)).toBe('empty');
  });

  it.each([
    'https://maniahouse.co.kr/product/detail.html?product_no=26813',
    '  https://maniahouse.co.kr/product/sample/22764/  ',
    'http://maniahouse.co.kr/product/detail.html?product_no=5',
    'HTTPS://MANIAHOUSE.CO.KR/product/detail.html?product_no=5',
    // 프로토콜 없이 붙여 넣은 주소. 서버가 형식 오류로 알려 준다.
    'maniahouse.co.kr/product/detail.html?product_no=5',
    'www.maniahouse.co.kr/product/detail.html?product_no=5',
    // 다른 사이트의 주소도 주소다. 검색어로 샵에 보내지 않는다.
    'https://example.com/product/1',
    'ftp://example.com/file',
  ])('주소(%s)는 address', (value) => {
    expect(classifyInput(value)).toBe('address');
  });

  it.each([
    '넨도로이드 미쿠',
    '  figma 500  ',
    'Fate/Grand Order',
    '1/7 스케일',
    'Re:제로',
    '매니아하우스',
    'notmaniahouse.co.kr',
    'maniahouse.co.kr.example',
  ])('이름(%s)은 keyword', (value) => {
    expect(classifyInput(value)).toBe('keyword');
  });
});

describe('normalizeKeyword', () => {
  it('앞뒤 공백을 빼고 이어진 공백을 하나로 줄인다', () => {
    expect(normalizeKeyword('  넨도로이드 \t  미쿠\n')).toBe('넨도로이드 미쿠');
  });

  it('공백뿐이면 빈 문자열', () => {
    expect(normalizeKeyword('   ')).toBe('');
  });
});
