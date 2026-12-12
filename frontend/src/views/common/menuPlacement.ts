// 고르기 메뉴를 어느 쪽으로 펼지 정하는 순수 함수. 숫자는 base.css의 `.menu__list` 위치와 같다.

/** 버튼과 메뉴 사이의 간격(px). */
export const MENU_GAP = 4;
/** 메뉴가 버튼의 끝보다 밖으로 나가는 거리(px). 항목의 글자가 버튼의 글자와 같은 선에 선다. */
export const MENU_INSET = 14;

interface Box {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

interface Size {
  width: number;
  height: number;
}

export interface MenuPlacement {
  /** 버튼 위로 편다. 아니면 아래로 편다. */
  up: boolean;
  /** 버튼의 오른쪽 끝에 맞춰 편다. 아니면 왼쪽 끝에 맞춘다. */
  end: boolean;
}

/**
 * `button`은 화면에서 버튼이 놓인 자리, `list`는 메뉴의 크기, `viewport`는 화면의 크기다.
 * - 아래에 자리가 모자라고 위에 자리가 있으면 위로 편다. 화면 맨 아랫줄에서 메뉴가 문서를 늘리지 않는다.
 * - 왼쪽 끝에 맞추면 화면 오른쪽을 넘고 오른쪽 끝에 맞추면 들어가면 오른쪽 끝에 맞춘다.
 *   메뉴가 화면 밖으로 나가 가로 스크롤이 생기지 않는다.
 */
export function placeMenu(button: Box, list: Size, viewport: Size): MenuPlacement {
  const needed = list.height + MENU_GAP;
  const up = viewport.height - button.bottom < needed && button.top >= needed;

  const crossesRight = button.left - MENU_INSET + list.width > viewport.width;
  const endRight = button.right + MENU_INSET;
  const fitsFromEnd = endRight <= viewport.width && endRight - list.width >= 0;

  return { up, end: crossesRight && fitsFromEnd };
}
