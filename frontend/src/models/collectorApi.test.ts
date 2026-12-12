import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './apiError';
import { fetchCollectorStatus, resumeCollector } from './collectorApi';

const COLLECTOR = {
  requests_today: 3,
  daily_limit: 100,
  paused_today: false,
  halted: false,
};

function stubJson(body: unknown, status = 200) {
  const mock = vi.fn(
    async (..._args: Parameters<typeof fetch>) =>
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
  );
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

describe('fetchCollectorStatus', () => {
  it('수집 현황을 GET으로 읽는다', async () => {
    const fetchMock = stubJson(COLLECTOR);

    const collector = await fetchCollectorStatus();

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/collector');
    expect(init?.method).toBe('GET');
    expect(collector).toEqual(COLLECTOR);
  });

  it('3일 연속 거절로 중지된 상태를 읽는다', async () => {
    stubJson({ ...COLLECTOR, paused_today: true, halted: true, extra: 1 });

    expect(await fetchCollectorStatus()).toEqual({ ...COLLECTOR, paused_today: true, halted: true });
  });

  it.each([
    ['빈 객체', {}],
    ['중지 여부가 빠짐', { ...COLLECTOR, halted: undefined }],
    ['중지 여부가 숫자', { ...COLLECTOR, halted: 1 }],
    ['오늘 중지 여부가 글자', { ...COLLECTOR, paused_today: 'false' }],
    ['요청 수가 글자', { ...COLLECTOR, requests_today: '3' }],
  ])('모양이 다른 응답은 읽지 못한 응답으로 본다: %s', async (_name, body) => {
    stubJson(body);

    expect((await catchError(fetchCollectorStatus())).code).toBe('bad_response');
  });
});

describe('resumeCollector', () => {
  it('본문 없이 POST로 보내고 풀린 뒤의 수집 현황을 돌려준다', async () => {
    const fetchMock = stubJson({ ...COLLECTOR, paused_today: true });

    const collector = await resumeCollector();

    const [path, init] = fetchMock.mock.calls[0] ?? [];
    expect(path).toBe('/api/collector/resume');
    expect(init?.method).toBe('POST');
    expect(init?.body).toBeUndefined();
    expect(init?.headers).not.toHaveProperty('Content-Type');
    expect(collector).toEqual({ ...COLLECTOR, paused_today: true });
  });

  it('모양이 다른 응답은 읽지 못한 응답으로 본다', async () => {
    stubJson({ ok: true });

    expect((await catchError(resumeCollector())).code).toBe('bad_response');
  });

  it('서버가 준 오류 문구를 그대로 전한다', async () => {
    stubJson({ error: { code: 'forbidden', message: '허용되지 않은 요청입니다.' } }, 403);

    const error = await catchError(resumeCollector());

    expect(error.code).toBe('forbidden');
    expect(error.message).toBe('허용되지 않은 요청입니다.');
  });
});
