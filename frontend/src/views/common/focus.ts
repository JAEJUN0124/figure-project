// 초점을 가진 요소가 사라졌을 때 초점을 옮겨 주는 일.
// 버튼이 글자로 바뀌거나 줄이 목록에서 빠지면 초점이 문서로 돌아가, 키보드로는 처음부터 다시 가야 한다.

/** 초점을 잃었는지: 초점이 문서로 돌아갔거나, 숨긴 화면 안의 요소에 남아 있다. */
export function isFocusLost(): boolean {
  const active = document.activeElement;
  return active === null || active === document.body || active.closest('[hidden]') !== null;
}

/** 초점을 잃었으면 `target`으로 옮긴다. 사용자가 다른 곳으로 옮겨 둔 초점은 빼앗지 않는다. */
export function focusIfLost(target: HTMLElement | null | undefined): void {
  if (isFocusLost()) {
    target?.focus();
  }
}

/**
 * 화면이 다시 그려진 뒤에 초점을 잃었는지 보고, 잃었으면 `find`가 찾은 요소로 옮긴다.
 * 서버 응답으로 화면이 바뀌는 동작 뒤에 쓴다.
 */
export function focusIfLostSoon(find: () => HTMLElement | null | undefined): void {
  requestAnimationFrame(() => focusIfLost(find()));
}
