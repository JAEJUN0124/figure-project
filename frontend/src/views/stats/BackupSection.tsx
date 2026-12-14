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
const FILE_ID = 'backup-file';

/**
 * 백업 구역 (docs/screens.md 4.2): 검은 주 버튼 `백업 받기`와 글자만 있는 `되돌리기`.
 * `되돌리기`는 파일을 고르는 창을 열고, 서버가 파일을 확인하면 두 버튼 자리가 파일의 내용 한 줄과
 * `되돌리기 확인`·`취소`로 바뀐다. 되돌리는 동안에는 그 자리에 `되돌리는 중`만 보인다.
 * 고른 파일을 서버가 확인하는 동안에는 `되돌리기`를 누를 수 없다.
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

  // 파일을 확인하는 동안에는 `되돌리기`가 비활성이라 거기 있던 초점이 사라진다.
  // 확인하지 못해 두 버튼이 그대로 남았으면 초점을 돌려놓는다.
  const { checking } = backup;
  const wasChecking = useRef(false);
  useEffect(() => {
    if (wasChecking.current && !checking) {
      focusIfLost(restoreRef.current);
    }
    wasChecking.current = checking;
  }, [checking]);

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
          // 확인하는 사이에 다시 고른 파일이 말없이 버려지지 않게 막아 둔다.
          disabled={checking}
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
        <p id={FILE_ID} className="backup__file">
          {formatBackupSummary(stage.summary)}
        </p>
        {stage.phase === 'confirm' ? (
          <ConfirmButtons
            label="백업에서 되돌리기"
            describedBy={FILE_ID}
            confirmLabel="되돌리기 확인"
            busy={false}
            onConfirm={handleConfirm}
            onCancel={handleCancel}
          />
        ) : (
          // 누를 수 있는 것이 아니라 진행 중임을 알리는 글자다. 화면 읽기 프로그램에도 알린다.
          <div className="text-buttons">
            <p className="text-buttons__note" role="status">
              되돌리는 중
            </p>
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
