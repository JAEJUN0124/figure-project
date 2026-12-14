import { useEffect, useRef, useState } from 'react';
import { ConfirmButtons } from '../common/ConfirmButtons';

interface Props {
  /** 서버 응답을 기다리는 중. 그동안은 누를 수 없다. */
  saving: boolean;
  /** 지우지 못한 이유. 버튼 아래에 보여 준다. */
  error: string | null;
  /** 상품을 지운다. 지워지면 화면이 목록으로 옮겨 간다. */
  onDelete: () => void;
  /** 그만둘 때 지우지 못한 이유를 지운다. */
  onDismissError: () => void;
}

/**
 * 상품 삭제 (docs/screens.md 3.4): 회색 글자의 `삭제`. 누르면 같은 자리가 빨간 `삭제 확인`과
 * `취소`로 바뀌고 초점이 `취소`로 간다. `취소`나 Esc로 돌아오면 초점은 `삭제`로 간다.
 */
export function DeleteItem({ saving, error, onDelete, onDismissError }: Props) {
  const [confirming, setConfirming] = useState(false);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);

  useEffect(() => {
    if (!confirming && returnFocus.current) {
      returnFocus.current = false;
      deleteRef.current?.focus();
    }
  }, [confirming]);

  const cancel = () => {
    // 다른 자리(결제 기록 등)의 실패 이유는 건드리지 않는다.
    if (error !== null) {
      onDismissError();
    }
    returnFocus.current = true;
    setConfirming(false);
  };

  return (
    <div className="remove">
      {confirming ? (
        <ConfirmButtons
          label="상품 삭제"
          confirmLabel="삭제 확인"
          busy={saving}
          onConfirm={onDelete}
          onCancel={cancel}
        />
      ) : (
        <div className="text-buttons">
          <button
            ref={deleteRef}
            className="text-button"
            type="button"
            onClick={() => setConfirming(true)}
          >
            삭제
          </button>
        </div>
      )}
      {error !== null && (
        <p className="remove__error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
