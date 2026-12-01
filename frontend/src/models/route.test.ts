import { describe, expect, it } from 'vitest';
import { SCREEN_PATHS, SCREENS, screenFromPath } from './route';

describe('screenFromPath', () => {
  it('화면마다 정한 주소는 그 화면으로 돌아온다', () => {
    for (const screen of SCREENS) {
      expect(screenFromPath(SCREEN_PATHS[screen])).toBe(screen);
    }
  });

  it('끝에 붙은 빗금은 무시한다', () => {
    expect(screenFromPath('/stats/')).toBe('stats');
  });

  it('모르는 경로와 비슷한 경로는 목록으로 본다', () => {
    expect(screenFromPath('')).toBe('list');
    expect(screenFromPath('/nothing')).toBe('list');
    expect(screenFromPath('/stats/2026')).toBe('list');
    expect(screenFromPath('/statsx')).toBe('list');
    expect(screenFromPath('/STATS')).toBe('list');
  });
});
