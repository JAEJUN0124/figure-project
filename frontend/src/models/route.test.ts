import { describe, expect, it } from 'vitest';
import {
  cameFrom,
  canGoBackTo,
  entryState,
  itemPath,
  pathOfPlace,
  placeFromPath,
  SCREEN_PATHS,
  SCREENS,
  toggleScreen,
  type Place,
} from './route';

describe('placeFromPath', () => {
  it('화면마다 정한 주소는 그 화면으로 돌아온다', () => {
    for (const screen of SCREENS) {
      expect(placeFromPath(SCREEN_PATHS[screen])).toEqual({ screen });
    }
  });

  it('끝에 붙은 빗금은 무시한다', () => {
    expect(placeFromPath('/stats/')).toEqual({ screen: 'stats' });
    expect(placeFromPath('/items/12/')).toEqual({ screen: 'detail', itemId: 12 });
  });

  it('모르는 경로와 비슷한 경로는 목록으로 본다', () => {
    for (const path of ['', '/nothing', '/stats/2026', '/statsx', '/STATS']) {
      expect(placeFromPath(path)).toEqual({ screen: 'list' });
    }
  });

  it('상품 번호가 붙은 주소는 그 상품의 상세 화면이다', () => {
    expect(placeFromPath('/items/1')).toEqual({ screen: 'detail', itemId: 1 });
    expect(placeFromPath('/items/2048')).toEqual({ screen: 'detail', itemId: 2048 });
  });

  it('서버가 받는 가장 큰 번호까지만 상품 번호로 본다', () => {
    expect(placeFromPath('/items/2147483647')).toEqual({ screen: 'detail', itemId: 2147483647 });
    expect(placeFromPath('/items/2147483648')).toEqual({ screen: 'list' });
    expect(placeFromPath('/items/4294967296')).toEqual({ screen: 'list' });
    expect(placeFromPath('/items/9007199254740991')).toEqual({ screen: 'list' });
  });

  it.each([
    '/items',
    '/items/',
    '/items/0',
    '/items/-3',
    '/items/012',
    '/items/1.5',
    '/items/1e3',
    '/items/abc',
    '/items/12/history',
    '/item/12',
    '/ITEMS/12',
    '/items/99999999999999999999',
  ])('양의 정수 번호가 아닌 주소(%s)는 목록으로 본다', (path) => {
    expect(placeFromPath(path)).toEqual({ screen: 'list' });
  });
});

describe('pathOfPlace', () => {
  it('주소로 바꾼 것을 다시 읽으면 같은 곳이다', () => {
    const places: Place[] = [
      { screen: 'list' },
      { screen: 'stats' },
      { screen: 'detail', itemId: 7 },
    ];
    for (const place of places) {
      expect(placeFromPath(pathOfPlace(place))).toEqual(place);
    }
  });

  it('상세 화면의 주소는 /items/<id>다', () => {
    expect(itemPath(7)).toBe('/items/7');
    expect(pathOfPlace({ screen: 'detail', itemId: 7 })).toBe('/items/7');
  });
});

describe('toggleScreen', () => {
  it('상세 화면에서는 목록이 고른 칸이다', () => {
    expect(toggleScreen({ screen: 'detail', itemId: 7 })).toBe('list');
  });

  it('목록과 통계는 그 화면이 고른 칸이다', () => {
    expect(toggleScreen({ screen: 'list' })).toBe('list');
    expect(toggleScreen({ screen: 'stats' })).toBe('stats');
  });
});

describe('entryState와 cameFrom', () => {
  it('옮겨 오기 전의 주소를 적어 두었다가 다시 읽는다', () => {
    expect(cameFrom(entryState('/'))).toBe('/');
    expect(cameFrom(entryState('/stats'))).toBe('/stats');
  });

  it('브라우저가 기록을 옮겨 적어(복사해) 돌려준 값도 읽는다', () => {
    expect(cameFrom(JSON.parse(JSON.stringify(entryState('/items/7'))))).toBe('/items/7');
  });

  it.each([
    ['적힌 것이 없음', null],
    ['값이 없음', undefined],
    ['빈 객체', {}],
    ['글자', '/'],
    ['주소가 숫자', { from: 1 }],
    ['주소가 없음', { from: null }],
    ['다른 도구가 적은 값', { key: 'abc' }],
  ])('도구가 적은 값이 아니면 null: %s', (_name, state) => {
    expect(cameFrom(state)).toBeNull();
  });
});

describe('canGoBackTo', () => {
  it('바로 앞 항목이 가려는 화면이면 뒤로 가기로 돌아간다', () => {
    expect(canGoBackTo(entryState('/'), { screen: 'list' })).toBe(true);
    expect(canGoBackTo(entryState('/stats'), { screen: 'stats' })).toBe(true);
  });

  it('다른 화면에서 들어왔으면 뒤로 가기로는 가려는 화면에 닿지 않는다', () => {
    // 통계의 가격 변동에서 상세로 들어온 경우. 삭제 뒤에는 목록으로 가야 한다.
    expect(canGoBackTo(entryState('/stats'), { screen: 'list' })).toBe(false);
    expect(canGoBackTo(entryState('/items/3'), { screen: 'list' })).toBe(false);
  });

  it('주소로 바로 연 화면이면 돌아갈 앞 항목을 알 수 없다', () => {
    expect(canGoBackTo(null, { screen: 'list' })).toBe(false);
    expect(canGoBackTo({}, { screen: 'list' })).toBe(false);
  });
});
