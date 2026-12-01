// 등록 영역의 입력값이 상품 주소인지 검색어인지 가른다.

export type InputKind = 'empty' | 'address' | 'keyword';

/** `https://`처럼 프로토콜로 시작하는 값. */
const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:\/\//i;
/** 프로토콜 없이 붙여 넣은 샵 주소(`maniahouse.co.kr/product/...`)도 주소로 본다. */
const HAS_SHOP_HOST = /(^|[/.@])maniahouse\.co\.kr([/:?#]|$)/i;

/**
 * 주소면 바로 등록하고, 아니면 샵에서 이름으로 찾는다.
 * 주소 형식이 맞는지는 서버가 검증한다. 여기서는 어느 쪽으로 보낼지만 정한다.
 */
export function classifyInput(value: string): InputKind {
  const trimmed = value.trim();
  if (trimmed === '') {
    return 'empty';
  }
  if (HAS_SCHEME.test(trimmed) || HAS_SHOP_HOST.test(trimmed)) {
    return 'address';
  }
  return 'keyword';
}

/** 앞뒤 공백을 빼고 이어진 공백을 하나로 줄인다. 서버가 하는 것과 같다. */
export function normalizeKeyword(value: string): string {
  return value.trim().split(/\s+/).join(' ');
}
