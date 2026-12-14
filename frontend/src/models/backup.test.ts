import { describe, expect, it } from 'vitest';
import { BACKUP_MAX_BYTES, isBackupTooLarge } from './backup';

describe('isBackupTooLarge', () => {
  it('상한은 20MB다', () => {
    expect(BACKUP_MAX_BYTES).toBe(20 * 1024 * 1024);
  });

  it('20MB까지는 보낸다', () => {
    expect(isBackupTooLarge(0)).toBe(false);
    expect(isBackupTooLarge(1024)).toBe(false);
    expect(isBackupTooLarge(BACKUP_MAX_BYTES)).toBe(false);
  });

  it('20MB를 1바이트라도 넘으면 보내지 않는다', () => {
    expect(isBackupTooLarge(BACKUP_MAX_BYTES + 1)).toBe(true);
    expect(isBackupTooLarge(100 * 1024 * 1024)).toBe(true);
  });
});
