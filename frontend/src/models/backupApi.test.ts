import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { BACKUP_DOWNLOAD_PATH, checkBackup, restoreBackup } from './backupApi';

const SUMMARY = { exported_at: '2026-12-10T09:00:00Z', items: 12, prices: 340, purchases: 9 };

const FILE = new TextEncoder().encode('{"app":"FigureVault","format":1,"items":[]}').buffer;

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function stubFetch(impl: (...args: Parameters<typeof fetch>) => Promise<Response>) {
  const mock = vi.fn(impl);
  vi.stubGlobal('fetch', mock);
  return mock;
}

async function catchError(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof ApiError) {
      return error;
    }
    throw error;
  }
  throw new Error('오류가 나야 한다');
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('BACKUP_DOWNLOAD_PATH', () => {
  it('백업 받기의 주소다', () => {
    expect(BACKUP_DOWNLOAD_PATH).toBe('/api/backup');
  });
});

describe.each([
  ['checkBackup', checkBackup, '/api/backup/check'],
  ['restoreBackup', restoreBackup, '/api/backup/restore'],
])('%s', (_name, request, path) => {
  it('파일의 내용을 그대로 POST로 보내고 들어 있는 것의 수를 읽는다', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(200, SUMMARY));

    const summary = await request(FILE);

    const [sentPath, init] = fetchMock.mock.calls[0] ?? [];
    expect(sentPath).toBe(path);
    expect(init?.method).toBe('POST');
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' });
    expect(init?.body).toBe(FILE);
    expect(summary).toEqual(SUMMARY);
  });

  it('응답에 없는 값은 버린다', async () => {
    stubFetch(async () => jsonResponse(200, { ...SUMMARY, format: 1 }));

    expect(await request(FILE)).toEqual(SUMMARY);
  });

  it.each([
    ['빈 객체', {}],
    ['받은 시각이 빠짐', { ...SUMMARY, exported_at: undefined }],
    ['받은 시각이 없음', { ...SUMMARY, exported_at: null }],
    ['상품 수가 글자', { ...SUMMARY, items: '12' }],
    ['가격 기록 수가 빠짐', { ...SUMMARY, prices: undefined }],
    ['결제 수가 빠짐', { ...SUMMARY, purchases: undefined }],
    ['객체가 아님', [SUMMARY]],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_case, body) => {
    stubFetch(async () => jsonResponse(200, body));

    expect((await catchError(request(FILE))).code).toBe('bad_response');
  });

  it.each([
    [
      'invalid_backup',
      422,
      '백업 파일을 읽지 못했습니다. FigureVault에서 받은 백업 파일인지 확인해 주세요.',
    ],
    [
      'backup_too_new',
      422,
      '더 새 버전의 FigureVault에서 받은 백업 파일입니다. 프로그램을 새 버전으로 바꾼 뒤 다시 시도해 주세요.',
    ],
    ['backup_too_large', 413, '백업 파일이 너무 큽니다.'],
  ])('서버가 거절하면(%s) 코드와 문구를 그대로 전한다', async (code, status, message) => {
    stubFetch(async () => jsonResponse(status, { error: { code, message } }));

    const error = await catchError(request(FILE));

    expect(error.code).toBe(code);
    expect(error.status).toBe(status);
    expect(error.message).toBe(message);
  });
});
