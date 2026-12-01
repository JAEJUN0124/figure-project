import { ApiError } from './apiError';

/**
 * 등록과 검색은 서버가 샵에 요청을 보내고, 앞선 요청이 밀려 있으면 그만큼 기다린다.
 * 샵 요청의 제한 시간(15초)과 재시도보다 충분히 길게 잡아, 정상 응답을 화면이 먼저 끊지 않게 한다.
 */
export const REQUEST_TIMEOUT_MS = 90_000;

type Method = 'GET' | 'POST' | 'PATCH';

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw ApiError.client('bad_response', response.status);
  }
}

/** 오류 응답(docs/api.md 5장)에서 코드와 문구를 꺼낸다. 형식이 다르면 일반 문구를 쓴다. */
function toApiError(status: number, body: unknown): ApiError {
  if (isRecord(body) && isRecord(body.error)) {
    const { code, message } = body.error;
    if (typeof message === 'string' && message.trim() !== '') {
      return new ApiError(typeof code === 'string' ? code : 'unknown', message, status);
    }
  }
  return ApiError.client('bad_response', status);
}

/**
 * `/api/...` 주소로 요청을 보내고 JSON 본문을 돌려준다.
 * 실패하면 항상 `ApiError`를 던진다.
 */
export async function requestJson(method: Method, path: string, body?: unknown): Promise<unknown> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const init: RequestInit = {
    method,
    headers,
    cache: 'no-store',
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === 'TimeoutError';
    throw ApiError.client(timedOut ? 'timeout' : 'network_error');
  }

  if (!response.ok) {
    let errorBody: unknown;
    try {
      errorBody = await response.json();
    } catch {
      errorBody = undefined;
    }
    throw toApiError(response.status, errorBody);
  }

  return readJson(response);
}

export { isRecord };
