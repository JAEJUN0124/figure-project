// 서버 응답의 모양을 확인할 때 쓰는 자료형 가드. 모양이 다르면 읽지 못한 응답으로 본다.

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function isString(value: unknown): value is string {
  return typeof value === 'string';
}

/** 유한한 수. NaN과 무한대는 값으로 받지 않는다. */
export function isNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function isBoolean(value: unknown): value is boolean {
  return typeof value === 'boolean';
}

/** `check`에 맞거나 null인 값. */
export function isNullable<T>(value: unknown, check: (v: unknown) => v is T): value is T | null {
  return value === null || check(value);
}
