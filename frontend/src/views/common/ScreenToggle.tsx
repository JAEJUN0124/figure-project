import type { MouseEvent } from 'react';
import { SCREEN_LABELS } from '../../models/labels';
import { SCREEN_PATHS, SCREENS, type Screen } from '../../models/route';

interface Props {
  screen: Screen;
  onGo: (screen: Screen) => void;
}

/**
 * 화면 이동: 화면 아래 가운데에 떠 있는 검은 바 (docs/screens.md 1장).
 * 지금 화면은 흰 칸으로 표시한다.
 */
export function ScreenToggle({ screen, onGo }: Props) {
  const handleClick = (event: MouseEvent<HTMLAnchorElement>, target: Screen) => {
    // 새 탭이나 새 창으로 여는 누르기는 브라우저에 맡긴다.
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    onGo(target);
  };

  return (
    <nav className="screen-toggle" aria-label="화면">
      {SCREENS.map((target) => (
        <a
          key={target}
          className="screen-toggle__item"
          href={SCREEN_PATHS[target]}
          aria-current={target === screen ? 'page' : undefined}
          onClick={(event) => handleClick(event, target)}
        >
          {SCREEN_LABELS[target]}
        </a>
      ))}
    </nav>
  );
}
