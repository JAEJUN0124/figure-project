import { useEffect, useRef, type KeyboardEvent } from 'react';
import { focusIfLost } from './focus';

interface Props {
  /** 실행하는 버튼의 글자. 예: `삭제 확인` */
  confirmLabel: string;
  /** 서버 응답을 기다리는 중. 그동안은 두 버튼을 누를 수 없다. */
  busy: boolean;
  onConfirm: () => void;
  /** `취소`를 누르거나 Esc를 쳤을 때. */
  onCancel: () => void;
}

/**
 * 되돌릴 수 없는 동작을 같은 자리에서 한 번 더 묻는 두 버튼: 빨간 글자의 확인과 회색 `취소`
 * (docs/screens.md 5.2). 놓이면 초점을 `취소`에 두어, Enter를 한 번 더 쳐도 실행되지 않게 한다.
 */
export function ConfirmButtons({ confirmLabel, busy, onConfirm, onCancel }: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const placed = useRef(false);

  useEffect(() => {
    if (!placed.current) {
      placed.current = true;
      cancelRef.current?.focus();
    } else if (!busy) {
      // 기다리는 동안 버튼이 비활성이라 초점이 사라진다. 실패해서 다시 물을 때 `취소`로 돌려놓는다.
      focusIfLost(cancelRef.current);
    }
  }, [busy]);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' && !busy) {
      event.preventDefault();
      onCancel();
    }
  };

  return (
    // 누르는 요소가 아니라, 안의 두 버튼에서 친 Esc를 받는 자리다.
    <div className="text-buttons" onKeyDown={handleKeyDown}>
      <button
        className="text-button text-button--danger"
        type="button"
        disabled={busy}
        onClick={onConfirm}
      >
        {confirmLabel}
      </button>
      <button
        ref={cancelRef}
        className="text-button"
        type="button"
        disabled={busy}
        onClick={onCancel}
      >
        취소
      </button>
    </div>
  );
}
