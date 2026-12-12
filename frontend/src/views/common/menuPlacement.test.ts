import { describe, expect, it } from 'vitest';
import { placeMenu } from './menuPlacement';

/** 메뉴는 너비 168px, 항목 셋에 안쪽 여백을 더해 높이 144px다. */
const LIST = { width: 168, height: 144 };

function button(left: number, width: number, top = 300): Parameters<typeof placeMenu>[0] {
  return { left, right: left + width, top, bottom: top + 44 };
}

describe('placeMenu', () => {
  const viewport = { width: 1280, height: 800 };

  it('자리가 넉넉하면 버튼 아래, 왼쪽 끝에 맞춰 편다', () => {
    expect(placeMenu(button(600, 90), LIST, viewport)).toEqual({ up: false, end: false });
  });

  it('아래에 자리가 모자라고 위에 자리가 있으면 위로 편다', () => {
    expect(placeMenu(button(600, 90, 700), LIST, viewport).up).toBe(true);
  });

  it('위에도 자리가 없으면 아래로 편다', () => {
    const short = { width: 1280, height: 200 };
    expect(placeMenu(button(600, 90, 100), LIST, short).up).toBe(false);
  });

  it('아래 자리가 딱 맞으면 아래로 편다', () => {
    // 버튼의 아래 끝 652에 간격 4와 메뉴 144를 더하면 800이다.
    expect(placeMenu(button(600, 90, 608), LIST, viewport).up).toBe(false);
    expect(placeMenu(button(600, 90, 609), LIST, viewport).up).toBe(true);
  });

  it('짧은 버튼이 화면 오른쪽 끝에 있어 메뉴가 넘치면 오른쪽 끝에 맞춘다', () => {
    // 상세 화면의 `보유` 버튼: 너비 50px, 오른쪽에 추적 스위치가 있다.
    const narrow = { width: 375, height: 800 };
    expect(placeMenu(button(241, 50), LIST, narrow).end).toBe(true);
  });

  it('메뉴의 오른쪽 끝이 화면 끝에 딱 닿으면 그대로 둔다', () => {
    const screen = { width: 400, height: 800 };
    // 왼쪽 끝 246 - 14 + 168 = 400.
    expect(placeMenu(button(246, 50), LIST, screen).end).toBe(false);
    expect(placeMenu(button(247, 50), LIST, screen).end).toBe(true);
  });

  it('줄이 바뀌어 버튼이 왼쪽에 있으면 왼쪽 끝에 맞춘다', () => {
    const narrow = { width: 320, height: 800 };
    expect(placeMenu(button(20, 50), LIST, narrow).end).toBe(false);
    expect(placeMenu(button(20, 90), LIST, narrow).end).toBe(false);
  });

  it('목록 화면의 줄처럼 오른쪽에 자리가 남으면 왼쪽 끝에 맞춘다', () => {
    expect(placeMenu(button(700, 116), LIST, viewport).end).toBe(false);
    // 좁은 화면의 줄: 이미지 너비만큼 들여 쓴 자리.
    expect(placeMenu(button(90, 90), LIST, { width: 375, height: 800 }).end).toBe(false);
  });

  it('오른쪽 끝에 맞춰도 화면을 벗어나면 왼쪽 끝에 맞춘 채로 둔다', () => {
    // 오른쪽 끝에 맞추면 왼쪽이 화면 밖으로 나간다.
    expect(placeMenu(button(100, 40), LIST, { width: 240, height: 800 }).end).toBe(false);
    // 버튼이 화면 오른쪽 끝에 붙어 있어 오른쪽 끝에 맞춰도 넘친다.
    expect(placeMenu(button(330, 40), LIST, { width: 375, height: 800 }).end).toBe(false);
  });
});
