import { describe, expect, it } from 'vitest';
import {
  buildListView,
  countByStatus,
  findItems,
  findMatcher,
  LIST_SORTS,
  matchesFind,
  sortItems,
  STATUS_FILTERS,
} from './itemList';
import type { ItemStatus } from './types';

interface Row {
  id: number;
  name: string;
  status: ItemStatus;
  price: number | null;
  first_price: number | null;
}

function row(
  id: number,
  name: string,
  status: ItemStatus,
  price: number | null,
  first_price: number | null,
): Row {
  return { id, name, status, price, first_price };
}

/** 목업 보드 7의 여섯 상품. 최근에 등록한 것이 앞이다. */
const LUMI = row(6, '1/7 스케일 은하 소녀 루미', 'wishlist', 332900, 349000);
const NOAH = row(5, '1/6 스케일 새벽의 마법사 노아', 'reserved', 349000, 339000);
const KAREN = row(4, '액션 피규어 달빛 검사 카렌', 'wishlist', 189000, 184000);
const CAT = row(3, '미니 피규어 별사탕 고양이', 'wishlist', 79000, 79000);
const SERA = row(2, '데포르메 하늘빛 기사 세라', 'reserved', 70000, 70000);
const ADEL = row(1, '1/8 스케일 붉은 용기사 아델', 'owned', 330000, 345000);

const ROWS = [LUMI, NOAH, KAREN, CAT, SERA, ADEL];

const ids = (rows: readonly Row[]) => rows.map((row) => row.id);

describe('matchesFind', () => {
  it('이름에 찾는 말이 들어 있으면 맞는다', () => {
    expect(matchesFind('1/7 스케일 은하 소녀 루미', '루미')).toBe(true);
    expect(matchesFind('1/7 스케일 은하 소녀 루미', '노아')).toBe(false);
  });

  it('대소문자를 가리지 않는다', () => {
    expect(matchesFind('Nendoroid Miku', 'nendoroid')).toBe(true);
    expect(matchesFind('nendoroid miku', 'MIKU')).toBe(true);
  });

  it('빈칸을 가리지 않는다', () => {
    expect(matchesFind('1/7 스케일 은하 소녀 루미', '은하소녀')).toBe(true);
    expect(matchesFind('은하소녀 루미', '은하 소녀')).toBe(true);
    expect(matchesFind('은하 소녀 루미', ' 소녀\t루미 ')).toBe(true);
  });

  it('전각 글자는 보통 글자로 본다', () => {
    expect(matchesFind('ＰＯＰ ＵＰ ＰＡＲＡＤＥ 미쿠', 'pop up')).toBe(true);
    expect(matchesFind('1/7 스케일', '１／７')).toBe(true);
  });

  it('찾는 말이 비어 있거나 빈칸뿐이면 모든 이름이 맞는다', () => {
    expect(matchesFind('루미', '')).toBe(true);
    expect(matchesFind('루미', '   ')).toBe(true);
  });
});

describe('findMatcher', () => {
  it('찾는 말을 한 번 받아 이름마다 가린다', () => {
    const matches = findMatcher('은하 소녀');
    expect(matches('1/7 스케일 은하 소녀 루미')).toBe(true);
    expect(matches('은하소녀 루미')).toBe(true);
    expect(matches('1/6 스케일 새벽의 마법사 노아')).toBe(false);
  });

  it('찾는 말이 비어 있으면 빈 이름까지 모두 맞는다', () => {
    expect(findMatcher('')('')).toBe(true);
    expect(findMatcher(' \t ')('루미')).toBe(true);
  });

  it('matchesFind와 같은 답을 낸다', () => {
    for (const find of ['루미', 'NENDO', '１／７', '없는이름', '']) {
      for (const name of ['1/7 스케일 은하 소녀 루미', 'Nendoroid Miku', '']) {
        expect(findMatcher(find)(name)).toBe(matchesFind(name, find));
      }
    }
  });
});

describe('findItems', () => {
  it('찾는 말이 이름에 든 상품만 순서대로 남긴다', () => {
    expect(ids(findItems(ROWS, '스케일'))).toEqual([6, 5, 1]);
    expect(ids(findItems(ROWS, '피규어'))).toEqual([4, 3]);
  });

  it('찾는 말이 비어 있으면 모두 남긴다', () => {
    expect(ids(findItems(ROWS, ''))).toEqual(ids(ROWS));
    expect(ids(findItems(ROWS, '  '))).toEqual(ids(ROWS));
  });

  it('맞는 상품이 없으면 빈 배열', () => {
    expect(findItems(ROWS, '없는이름')).toEqual([]);
  });

  it('받은 배열을 바꾸지 않고 새 배열을 돌려준다', () => {
    const found = findItems(ROWS, '');
    expect(found).not.toBe(ROWS);
  });
});

describe('countByStatus', () => {
  it('전체와 상태별 수를 센다', () => {
    expect(countByStatus(ROWS)).toEqual({ all: 6, wishlist: 3, reserved: 2, owned: 1 });
  });

  it('상품이 없으면 모두 0', () => {
    const counts = countByStatus([]);
    for (const filter of STATUS_FILTERS) {
      expect(counts[filter]).toBe(0);
    }
  });
});

describe('sortItems', () => {
  it('최근 등록은 받은 순서 그대로다', () => {
    expect(ids(sortItems(ROWS, 'recent'))).toEqual([6, 5, 4, 3, 2, 1]);
  });

  it('이름은 가나다순이다. 숫자로 시작하는 이름이 한글보다 앞이다', () => {
    expect(sortItems(ROWS, 'name').map((row) => row.name)).toEqual([
      '1/6 스케일 새벽의 마법사 노아',
      '1/7 스케일 은하 소녀 루미',
      '1/8 스케일 붉은 용기사 아델',
      '데포르메 하늘빛 기사 세라',
      '미니 피규어 별사탕 고양이',
      '액션 피규어 달빛 검사 카렌',
    ]);
  });

  it('이름 속의 숫자는 크기로 견준다', () => {
    const scales = [
      { ...LUMI, id: 1, name: '1/12 스케일' },
      { ...LUMI, id: 2, name: '1/7 스케일' },
    ];
    expect(ids(sortItems(scales, 'name'))).toEqual([2, 1]);
  });

  it('높은 가격은 현재가가 높은 것이 위다', () => {
    expect(ids(sortItems(ROWS, 'price_high'))).toEqual([5, 6, 1, 4, 3, 2]);
  });

  it('낮은 가격은 현재가가 낮은 것이 위다', () => {
    expect(ids(sortItems(ROWS, 'price_low'))).toEqual([2, 3, 4, 1, 6, 5]);
  });

  it('가격을 모르는 상품은 가격으로 정렬할 때 맨 아래에 둔다', () => {
    const unknown: Row = { ...KAREN, id: 9, price: null, first_price: null };
    const rows = [unknown, ...ROWS];
    expect(ids(sortItems(rows, 'price_high')).at(-1)).toBe(9);
    expect(ids(sortItems(rows, 'price_low')).at(-1)).toBe(9);
    expect(ids(sortItems(rows, 'price_low'))[0]).toBe(2);
  });

  it('가격을 모르는 상품끼리는 최근 등록순이다', () => {
    const rows = [
      { ...KAREN, id: 9, price: null },
      { ...LUMI, id: 8 },
      { ...KAREN, id: 7, price: null },
    ];
    expect(ids(sortItems(rows, 'price_high'))).toEqual([8, 9, 7]);
    expect(ids(sortItems(rows, 'price_low'))).toEqual([8, 9, 7]);
  });

  it('값이 같으면 최근에 등록한 것이 위다', () => {
    const rows = [
      { ...CAT, id: 13, price: 70000 },
      { ...CAT, id: 12, price: 90000 },
      { ...CAT, id: 11, price: 70000 },
      { ...CAT, id: 10, price: 90000 },
    ];
    expect(ids(sortItems(rows, 'price_high'))).toEqual([12, 10, 13, 11]);
    expect(ids(sortItems(rows, 'price_low'))).toEqual([13, 11, 12, 10]);
    // 이름이 모두 같다.
    expect(ids(sortItems(rows, 'name'))).toEqual([13, 12, 11, 10]);
  });

  it('많이 내림은 등록 때보다 많이 내린 것이 위다', () => {
    // 루미는 16,100원, 아델은 15,000원 내렸다. 나머지는 올랐거나 그대로다.
    expect(ids(sortItems(ROWS, 'drop')).slice(0, 2)).toEqual([6, 1]);
  });

  it('많이 내림에서 내리지 않은 상품은 내린 상품 아래에 최근 등록순으로 놓는다', () => {
    // 오른 상품(노아, 카렌)도 그대로인 상품(고양이, 세라)도 오른 크기와 상관없이 등록순이다.
    expect(ids(sortItems(ROWS, 'drop'))).toEqual([6, 1, 5, 4, 3, 2]);
  });

  it('많이 내림에서 가격을 모르는 상품은 내리지 않은 상품과 함께 등록순으로 놓는다', () => {
    const rows = [
      { ...KAREN, id: 9, price: null },
      { ...CAT, id: 8, first_price: null },
      ADEL,
      { ...CAT, id: 0 },
    ];
    expect(ids(sortItems(rows, 'drop'))).toEqual([1, 9, 8, 0]);
  });

  it('똑같이 내린 상품은 최근에 등록한 것이 위다', () => {
    const rows = [
      { ...CAT, id: 3, price: 69000 },
      { ...CAT, id: 2, price: 59000 },
      { ...CAT, id: 1, price: 69000 },
    ];
    expect(ids(sortItems(rows, 'drop'))).toEqual([2, 3, 1]);
  });

  it('받은 배열을 바꾸지 않는다', () => {
    const before = ids(ROWS);
    for (const sort of LIST_SORTS) {
      sortItems(ROWS, sort);
    }
    expect(ids(ROWS)).toEqual(before);
  });
});

describe('buildListView', () => {
  it('처음 값(전체, 찾는 말 없음, 최근 등록)이면 모든 상품을 받은 순서대로 보여 준다', () => {
    const view = buildListView(ROWS, { status: 'all', find: '', sort: 'recent' });
    expect(ids(view.visible)).toEqual([6, 5, 4, 3, 2, 1]);
    expect(view.counts).toEqual({ all: 6, wishlist: 3, reserved: 2, owned: 1 });
    expect(view.nothingFound).toBe(false);
  });

  it('고른 상태의 상품만 보여 주고, 수는 고르기 전의 것이다', () => {
    const view = buildListView(ROWS, { status: 'reserved', find: '', sort: 'recent' });
    expect(ids(view.visible)).toEqual([5, 2]);
    expect(view.counts.all).toBe(6);
  });

  it('찾는 동안에는 상태 고르기의 수도 찾은 것 기준이다', () => {
    const view = buildListView(ROWS, { status: 'all', find: '루미', sort: 'recent' });
    expect(ids(view.visible)).toEqual([6]);
    expect(view.counts).toEqual({ all: 1, wishlist: 1, reserved: 0, owned: 0 });
    expect(view.nothingFound).toBe(false);
  });

  it('찾기, 상태, 정렬을 함께 건다', () => {
    const view = buildListView(ROWS, { status: 'wishlist', find: '피규어', sort: 'price_low' });
    expect(ids(view.visible)).toEqual([3, 4]);
    expect(view.counts).toEqual({ all: 2, wishlist: 2, reserved: 0, owned: 0 });
  });

  it('찾는 말에 맞는 상품이 없으면 그렇다고 알린다', () => {
    const view = buildListView(ROWS, { status: 'all', find: '없는이름', sort: 'recent' });
    expect(view.visible).toEqual([]);
    expect(view.nothingFound).toBe(true);
    expect(view.counts).toEqual({ all: 0, wishlist: 0, reserved: 0, owned: 0 });
  });

  it('찾은 상품은 있지만 고른 상태에는 없으면 찾지 못한 것이 아니다', () => {
    const view = buildListView(ROWS, { status: 'owned', find: '루미', sort: 'recent' });
    expect(view.visible).toEqual([]);
    expect(view.nothingFound).toBe(false);
  });

  it('등록한 상품이 없으면 찾지 못한 것이 아니다', () => {
    const view = buildListView([] as Row[], { status: 'all', find: '루미', sort: 'recent' });
    expect(view.visible).toEqual([]);
    expect(view.nothingFound).toBe(false);
  });
});
