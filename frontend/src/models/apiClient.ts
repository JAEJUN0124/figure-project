import { ApiError } from './apiError';
import { isRecord } from './guards';

/**
 * 등록과 검색은 서버가 샵에 요청을 보내고, 앞선 요청이 밀려 있으면 그만큼 기다린다.
 * 샵 요청의 제한 시간(15초)과 재시도보다 충분히 길게 잡아, 정상 응답을 화면이 먼저 끊지 않게 한다.
 */
export const REQUEST_TIMEOUT_MS = 90_000;

type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE';

/** 본문이 없는 성공 응답. 상품 삭제가 이것을 돌려준다. */
const NO_CONTENT = 204;

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw ApiError.client('bad_response', response.status);
  }
}

/** 오류 응답(docs/api.md 7장)에서 코드와 문구를 꺼낸다. 형식이 다르면 일반 문구를 쓴다. */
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
 * 요청을 보내고 응답의 JSON 본문을 돌려준다. `body`는 이미 JSON으로 적힌 본문이다.
 * 본문이 없는 성공 응답(204)이면 `undefined`를 돌려준다. 실패하면 항상 `ApiError`를 던진다.
 */
async function send(method: Method, path: string, body?: BodyInit): Promise<unknown> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const init: RequestInit = {
    method,
    headers,
    cache: 'no-store',
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = body;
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

  if (response.status === NO_CONTENT) {
    return undefined;
  }
  return readJson(response);
}

/**
 * `/api/...` 주소로 요청을 보내고 JSON 본문을 돌려준다. `body`는 JSON으로 바꿔 보낸다.
 * 본문이 없는 성공 응답(204)이면 `undefined`를 돌려준다. 실패하면 항상 `ApiError`를 던진다.
 */
export async function requestJson(method: Method, path: string, body?: unknown): Promise<unknown> {
  return send(method, path, body === undefined ? undefined : JSON.stringify(body));
}

/**
 * JSON 파일의 내용을 고치지 않고 그대로 본문으로 보낸다. 백업 파일의 확인과 되돌리기에 쓴다.
 * 읽어서 다시 적지 않으므로 서버가 받는 것이 파일에 든 것과 한 글자도 다르지 않다.
 */
export async function postJsonFile(path: string, content: ArrayBuffer): Promise<unknown> {
  return send('POST', path, content);
}
