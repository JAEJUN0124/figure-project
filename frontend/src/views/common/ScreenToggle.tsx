import { SCREEN_LABELS } from '../../models/labels';
import { SCREEN_PATHS, SCREENS, type Screen } from '../../models/route';
import { isPlainClick } from './linkClick';

interface Props {
  /** 고른 칸으로 표시할 화면. */
  screen: Screen;
  /**
   * 고른 칸이 지금 화면 그 자체인지. 상세 화면에서는 `목록`이 고른 칸이지만 지금 화면은 아니고,
   * 누르면 목록으로 간다.
   */
  exact: boolean;
  onGo: (screen: Screen) => void;
}

/**
 * 화면 이동: 화면 아래 가운데에 떠 있는 검은 바 (docs/screens.md 1장).
 * 지금 화면은 흰 칸으로 표시한다.
 */
export function ScreenToggle({ screen, exact, onGo }: Props) {
  return (
    <nav className="screen-toggle" aria-label="화면">
      {SCREENS.map((target) => (
        <a
          key={target}
          className="screen-toggle__item"
          href={SCREEN_PATHS[target]}
          aria-current={target === screen ? (exact ? 'page' : 'true') : undefined}
          onClick={(event) => {
            // 새 탭이나 새 창으로 여는 누르기는 브라우저에 맡긴다.
            if (isPlainClick(event)) {
              event.preventDefault();
              onGo(target);
            }
          }}
        >
          {SCREEN_LABELS[target]}
        </a>
      ))}
    </nav>
  );
}
