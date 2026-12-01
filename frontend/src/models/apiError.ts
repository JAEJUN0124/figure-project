/** 서버와 연결하지 못했거나 응답이 없을 때 쓰는 코드. 서버가 준 코드가 아니다. */
export type ClientErrorCode = 'network_error' | 'timeout' | 'bad_response';

export const FALLBACK_MESSAGES: Record<ClientErrorCode, string> = {
  network_error:
    '서버에 연결하지 못했습니다. FigureVault가 실행 중인지 확인한 뒤 다시 시도해 주세요.',
  timeout: '서버 응답이 너무 오래 걸립니다. 잠시 뒤 다시 시도해 주세요.',
  bad_response: '서버 응답을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.',
};

/**
 * API 호출이 실패했을 때 던지는 오류.
 * `message`는 화면에 그대로 보여 줄 수 있는 한국어 문장이다.
 */
export class ApiError extends Error {
  readonly code: string;
  /** HTTP 상태. 응답을 받지 못했으면 null. */
  readonly status: number | null;

  constructor(code: string, message: string, status: number | null) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }

  static client(code: ClientErrorCode, status: number | null = null): ApiError {
    return new ApiError(code, FALLBACK_MESSAGES[code], status);
  }
}

/** 어떤 값이 던져졌든 화면에 보여 줄 문장으로 바꾼다. */
export function toErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  return FALLBACK_MESSAGES.bad_response;
}
