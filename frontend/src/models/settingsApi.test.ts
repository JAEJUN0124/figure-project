import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { fetchSettings, updateSettings } from './settingsApi';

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

describe('fetchSettings', () => {
  it('설정 둘을 GET으로 읽는다', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(200, { autostart: false, notify: true }));

    const settings = await fetchSettings();

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/settings');
    expect(init?.method).toBe('GET');
    expect(settings).toEqual({ autostart: false, notify: true });
  });

  it('쓸 수 없는 설정은 null로 읽는다', async () => {
    stubFetch(async () => jsonResponse(200, { autostart: null, notify: null }));

    expect(await fetchSettings()).toEqual({ autostart: null, notify: null });
  });

  it('한쪽만 쓸 수 있는 응답도 읽는다', async () => {
    stubFetch(async () => jsonResponse(200, { autostart: null, notify: true }));

    expect(await fetchSettings()).toEqual({ autostart: null, notify: true });
  });

  it('응답에 없는 값은 버린다', async () => {
    stubFetch(async () => jsonResponse(200, { autostart: true, notify: false, theme: 'dark' }));

    expect(await fetchSettings()).toEqual({ autostart: true, notify: false });
  });

  it.each([
    ['빈 객체', {}],
    ['자동 실행이 빠짐', { notify: true }],
    ['알림이 빠짐', { autostart: false }],
    ['자동 실행이 숫자', { autostart: 1, notify: true }],
    ['알림이 글자', { autostart: false, notify: 'true' }],
    ['객체가 아님', [false, true]],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_name, body) => {
    stubFetch(async () => jsonResponse(200, body));

    expect((await catchError(fetchSettings())).code).toBe('bad_response');
  });
});

describe('updateSettings', () => {
  it('바꿀 속성만 PATCH로 보내고 바뀐 뒤의 설정을 읽는다', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(200, { autostart: true, notify: true }));

    const settings = await updateSettings({ autostart: true });

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/settings');
    expect(init?.method).toBe('PATCH');
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' });
    expect(init?.body).toBe(JSON.stringify({ autostart: true }));
    expect(settings).toEqual({ autostart: true, notify: true });
  });

  it('쓸 수 없는 설정이면 서버가 준 문구를 그대로 전한다', async () => {
    stubFetch(async () =>
      jsonResponse(409, {
        error: { code: 'not_available', message: '지금 실행 방식에서는 쓸 수 없는 설정입니다.' },
      }),
    );

    const error = await catchError(updateSettings({ notify: false }));

    expect(error.code).toBe('not_available');
    expect(error.message).toBe('지금 실행 방식에서는 쓸 수 없는 설정입니다.');
  });
});
