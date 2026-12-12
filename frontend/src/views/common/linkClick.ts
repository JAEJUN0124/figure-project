interface ClickKeys {
  button: number;
  metaKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
}

/**
 * 그냥 왼쪽으로 누른 것인지. 가운데 버튼이나 Ctrl·Shift 등을 함께 누른 것은
 * 새 탭이나 새 창으로 여는 누르기이므로 브라우저에 맡긴다.
 */
export function isPlainClick(event: ClickKeys): boolean {
  return (
    event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
  );
}
