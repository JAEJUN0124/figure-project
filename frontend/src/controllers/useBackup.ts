import { useCallback, useRef, useState } from 'react';
import { ApiError, toErrorMessage } from '../models/apiError';
import {
  BACKUP_TOO_LARGE_MESSAGE,
  BACKUP_UNREADABLE_MESSAGE,
  isBackupTooLarge,
} from '../models/backup';
import { BACKUP_DOWNLOAD_PATH, checkBackup, restoreBackup } from '../models/backupApi';
import type { BackupSummary } from '../models/types';

/**
 * 되돌리기의 단계.
 * - idle: `백업 받기`와 `되돌리기` 두 버튼이 보인다
 * - confirm: 서버가 확인한 파일의 내용을 보여 주고 한 번 더 묻는다
 * - restoring: 지금 기록을 파일의 내용으로 바꾸는 중
 */
export type RestoreStage =
  | { phase: 'idle' }
  | { phase: 'confirm'; summary: BackupSummary }
  | { phase: 'restoring'; summary: BackupSummary };

export interface BackupControl {
  /** 백업 파일을 내려받는 주소. 화면은 이 주소로 가는 내려받기 링크를 둔다. */
  downloadPath: string;
  stage: RestoreStage;
  /** 고른 파일을 읽어 서버에 확인을 맡기는 중. */
  checking: boolean;
  /** 두 버튼 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 고른 파일을 서버에 확인시킨다. 확인되면 `confirm` 단계로 간다. 성공하면 true. */
  choose: (file: File) => Promise<boolean>;
  /** 확인한 파일의 내용으로 되돌린다. 되돌릴 수 없다. 성공하면 true. */
  confirm: () => Promise<boolean>;
  /** 되돌리지 않고 두 버튼으로 돌아간다. */
  cancel: () => void;
}

interface Options {
  /** 기록이 바뀌었을 때(되돌렸거나, 되돌려졌는지 알 수 없을 때) 할 일. 통계와 목록을 다시 읽는 데 쓴다. */
  onRestored: () => void;
  /** 화면 읽기 프로그램에 알릴 결과 문장. */
  announce: (text: string) => void;
}

const IDLE: RestoreStage = { phase: 'idle' };

/**
 * 통계 화면 백업 구역의 컨트롤러 (docs/screens.md 4.2, docs/api.md 6장).
 * 되돌리기는 파일을 고르고 → 서버가 확인하고 → 한 번 더 눌러 확인한 뒤에 실행한다.
 */
export function useBackup({ onRestored, announce }: Options): BackupControl {
  const [stage, setStage] = useState<RestoreStage>(IDLE);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** 확인을 마친 파일의 내용. 되돌릴 때 같은 내용을 보낸다. 그사이에 파일이 바뀌어도 확인한 것만 들어간다. */
  const content = useRef<ArrayBuffer | null>(null);
  const busy = useRef(false);

  const choose = useCallback(
    async (file: File): Promise<boolean> => {
      if (busy.current) {
        return false;
      }
      setError(null);
      // 너무 큰 파일은 서버에 보내지 않는다.
      if (isBackupTooLarge(file.size)) {
        setError(BACKUP_TOO_LARGE_MESSAGE);
        return false;
      }
      busy.current = true;
      setChecking(true);
      try {
        let bytes: ArrayBuffer;
        try {
          bytes = await file.arrayBuffer();
        } catch {
          setError(BACKUP_UNREADABLE_MESSAGE);
          return false;
        }
        const summary = await checkBackup(bytes);
        content.current = bytes;
        setStage({ phase: 'confirm', summary });
        announce('백업 파일을 확인했습니다.');
        return true;
      } catch (caught) {
        setError(toErrorMessage(caught));
        return false;
      } finally {
        busy.current = false;
        setChecking(false);
      }
    },
    [announce],
  );

  const cancel = useCallback(() => {
    if (busy.current) {
      return;
    }
    content.current = null;
    setError(null);
    setStage(IDLE);
  }, []);

  const confirm = useCallback(async (): Promise<boolean> => {
    const bytes = content.current;
    if (busy.current || bytes === null) {
      return false;
    }
    busy.current = true;
    setError(null);
    setStage((current) =>
      current.phase === 'confirm' ? { phase: 'restoring', summary: current.summary } : current,
    );
    try {
      await restoreBackup(bytes);
      announce('백업에서 되돌렸습니다.');
      onRestored();
      return true;
    } catch (caught) {
      // 되돌리지 못했으면 두 버튼으로 돌아가 그 아래에 이유를 보여 준다.
      setError(toErrorMessage(caught));
      // 응답을 받지 못했으면 되돌려졌는지 알 수 없다. 그때도 값을 다시 읽게 한다.
      if (caught instanceof ApiError && caught.status === null) {
        onRestored();
      }
      return false;
    } finally {
      busy.current = false;
      content.current = null;
      setStage(IDLE);
    }
  }, [announce, onRestored]);

  return { downloadPath: BACKUP_DOWNLOAD_PATH, stage, checking, error, choose, confirm, cancel };
}
