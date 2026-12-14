// 백업 파일을 서버에 보내기 전에 화면이 보는 것 (docs/screens.md 4.2, docs/api.md 6장).

/** 백업 파일의 상한: 20MB. 서버의 상한과 같고, 넘는 파일은 보내지 않는다. */
export const BACKUP_MAX_BYTES = 20 * 1024 * 1024;

/** 상한을 넘는 파일을 골랐을 때 보여 줄 말. 서버의 `backup_too_large` 문구와 같다. */
export const BACKUP_TOO_LARGE_MESSAGE = '백업 파일이 너무 큽니다.';

/** 고른 파일을 브라우저가 읽지 못했을 때 보여 줄 말. 서버의 `invalid_backup` 문구와 같다. */
export const BACKUP_UNREADABLE_MESSAGE =
  '백업 파일을 읽지 못했습니다. FigureVault에서 받은 백업 파일인지 확인해 주세요.';

/** 파일의 크기(바이트)가 상한을 넘는지. 꼭 20MB인 파일은 보낸다. */
export function isBackupTooLarge(size: number): boolean {
  return size > BACKUP_MAX_BYTES;
}
