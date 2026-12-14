import { useEffect, useRef, type ChangeEvent } from 'react';
import type { BackupControl } from '../../controllers/useBackup';
import { ConfirmButtons } from '../common/ConfirmButtons';
import { focusIfLost } from '../common/focus';
import { formatBackupSummary } from '../common/format';

interface Props {
  /** 백업 받기와 되돌리기의 상태와 동작. */
  backup: BackupControl;
}

const TITLE_ID = 'backup-title';

/**
 * 백업 구역 (docs/screens.md 4.2): 검은 주 버튼 `백업 받기`와 글자만 있는 `되돌리기`.
 * `되돌리기`는 파일을 고르는 창을 열고, 서버가 파일을 확인하면 두 버튼 자리가 파일의 내용 한 줄과
 * `되돌리기 확인`·`취소`로 바뀐다. 되돌리는 동안에는 그 자리에 `되돌리는 중`만 보인다.
 */
export function BackupSection({ backup }: Props) {
  const { stage } = backup;
  const fileRef = useRef<HTMLInputElement>(null);
  const restoreRef = useRef<HTMLButtonElement>(null);
  /** 두 버튼으로 돌아왔을 때 초점을 `되돌리기`로 옮길지. `lost`이면 초점을 잃었을 때만 옮긴다. */
  const returnFocus = useRef<'always' | 'lost' | null>(null);

  const idle = stage.phase === 'idle';
  useEffect(() => {
    const mode = returnFocus.current;
    if (!idle || mode === null) {
      return;
    }
    returnFocus.current = null;
    if (mode === 'always') {
      restoreRef.current?.focus();
    } else {
      focusIfLost(restoreRef.current);
    }
  }, [idle]);

  const handleFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // 같은 파일을 다시 골라도 알 수 있게 비워 둔다.
    event.target.value = '';
    if (file !== undefined) {
      backup.choose(file);
    }
  };

  // `취소`나 Esc로 돌아오면 초점을 `되돌리기`로 돌려놓는다.
  const handleCancel = () => {
    returnFocus.current = 'always';
    backup.cancel();
  };

  // 끝나면(되돌렸든 못 했든) `되돌리는 중`이 사라진다. 그사이에 초점을 다른 곳으로 옮기지 않았으면
  // `되돌리기`로 옮긴다.
  const handleConfirm = () => {
    returnFocus.current = 'lost';
    backup.confirm();
  };

  let content;
  if (stage.phase === 'idle') {
    content = (
      <div className="backup__actions">
        {/* 서버가 파일 이름을 붙여 주므로 브라우저가 파일로 저장한다. 화면은 그대로 남는다. */}
        <a className="button-dark" href={backup.downloadPath} download>
          백업 받기
        </a>
        <button
          ref={restoreRef}
          className="text-button text-button--strong"
          type="button"
          aria-busy={backup.checking}
          onClick={() => fileRef.current?.click()}
        >
          되돌리기
        </button>
        <input
          ref={fileRef}
          type="file"
          accept="application/json,.json"
          hidden
          onChange={handleFile}
        />
      </div>
    );
  } else {
    content = (
      <>
        <p className="backup__file">{formatBackupSummary(stage.summary)}</p>
        {stage.phase === 'confirm' ? (
          <ConfirmButtons
            confirmLabel="되돌리기 확인"
            busy={false}
            onConfirm={handleConfirm}
            onCancel={handleCancel}
          />
        ) : (
          <div className="text-buttons">
            <button className="text-button" type="button" disabled>
              되돌리는 중
            </button>
          </div>
        )}
      </>
    );
  }

  return (
    <section className="stats-section" aria-labelledby={TITLE_ID}>
      <h2 id={TITLE_ID} className="stats-section__title">
        백업
      </h2>
      <div className="backup">
        {content}
        {backup.error !== null && (
          <p className="backup__error" role="alert">
            {backup.error}
          </p>
        )}
      </div>
    </section>
  );
}
