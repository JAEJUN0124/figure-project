import { describe, expect, it } from 'vitest';
import { isPlainClick } from './linkClick';

const plain = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };

describe('isPlainClick', () => {
  it('그냥 왼쪽으로 누른 것만 화면 안에서 옮긴다', () => {
    expect(isPlainClick(plain)).toBe(true);
  });

  it.each([
    ['가운데 버튼', { ...plain, button: 1 }],
    ['오른쪽 버튼', { ...plain, button: 2 }],
    ['Ctrl', { ...plain, ctrlKey: true }],
    ['Cmd', { ...plain, metaKey: true }],
    ['Shift', { ...plain, shiftKey: true }],
    ['Alt', { ...plain, altKey: true }],
  ])('%s을 쓴 누르기는 브라우저에 맡긴다', (_name, event) => {
    expect(isPlainClick(event)).toBe(false);
  });
});
