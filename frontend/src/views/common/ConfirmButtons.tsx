import { useEffect, useRef, type KeyboardEvent } from 'react';
import { focusIfLost } from './focus';

interface Props {
  /** 두 버튼 묶음의 이름. 화면에는 보이지 않고 화면 읽기 프로그램에 읽힌다. 예: `상품 삭제` */
  label: string;
  /** 무엇을 실행하는지 적은 요소의 id. 화면 읽기 프로그램이 묶음의 이름에 이어 읽는다. */
  describedBy?: string;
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
export function ConfirmButtons({
  label,
  describedBy,
  confirmLabel,
  busy,
  onConfirm,
  onCancel,
}: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  /** 여기의 확인 버튼을 눌러 기다리는 중인지. 다른 동작의 응답을 기다릴 때는 false다. */
  const confirmed = useRef(false);

  useEffect(() => {
    cancelRef.current?.focus();
  }, []);

  useEffect(() => {
    // 기다리는 동안 버튼이 비활성이라 누른 버튼의 초점이 사라진다. 실패해서 다시 물을 때 `취소`로
    // 돌려놓는다. 같은 화면의 다른 동작이 끝났을 때는 초점을 건드리지 않는다.
    if (!busy && confirmed.current) {
      confirmed.current = false;
      focusIfLost(cancelRef.current);
    }
  }, [busy]);

  const handleConfirm = () => {
    confirmed.current = true;
    onConfirm();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' && !busy) {
      event.preventDefault();
      onCancel();
    }
  };

  return (
    // 안의 두 버튼에서 친 Esc를 여기서 받는다.
    <div
      className="text-buttons"
      role="group"
      aria-label={label}
      aria-describedby={describedBy}
      onKeyDown={handleKeyDown}
    >
      <button
        className="text-button text-button--danger"
        type="button"
        disabled={busy}
        onClick={handleConfirm}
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
