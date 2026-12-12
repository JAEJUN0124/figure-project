// 서버 응답을 화면에 반영할지 정하는 규칙.
// 요청을 여럿 보내면 응답이 보낸 순서대로 오지 않을 수 있고, 조용히 다시 읽는 동안 사용자가 값을
// 고칠 수도 있다. 늦게 온 옛 응답이 새 값을 덮지 않게, 화면마다 순번을 세고 여기서 판단한다.

/** 화면이 값을 읽은 상태. `missing`은 그 상품이 없다는 답을 받은 것이다. */
export type LoadPhase = 'loading' | 'failed' | 'missing' | 'ready';

/**
 * 화면이나 창으로 돌아왔을 때 할 일.
 * - wait: 아무것도 하지 않는다
 * - reload: 처음부터 다시 읽는다. 그동안 불러오는 중 표시가 놓인다
 * - quiet: 보이던 값을 그대로 둔 채 읽는다. 실패하면 앞의 값을 그대로 둔다
 */
export type Revisit = 'wait' | 'reload' | 'quiet';

/**
 * 돌아왔을 때 값을 어떻게 다시 읽을지 정한다. `saving`은 수정의 응답을 기다리는 중인지다.
 * - 처음 읽는 중이면 그 응답을 기다린다. 조용한 읽기가 끼어들면 처음 보낸 요청의 응답이 버려져,
 *   조용한 읽기가 실패했을 때 화면이 불러오는 중에 머문다.
 * - 읽지 못한 채였으면 처음부터 다시 읽는다.
 * - 값이 보이고 있으면 조용히 읽는다. 수정을 기다리는 중이면 그 응답이 곧 새 값이므로 읽지 않는다.
 * - 없는 상품이라는 답을 받았으면 다시 묻지 않는다.
 */
export function revisitAction(phase: LoadPhase, saving = false): Revisit {
  switch (phase) {
    case 'loading':
    case 'missing':
      return 'wait';
    case 'failed':
      return 'reload';
    case 'ready':
      return saving ? 'wait' : 'quiet';
  }
}

/**
 * 응답이 가장 나중에 보낸 요청의 것인지. 요청을 보낼 때마다, 그리고 그 사이의 값을 낡게 만드는
 * 수정을 보낼 때마다 순번을 올린다. `sent`는 요청을 보낼 때의 순번, `latest`는 지금의 순번이다.
 */
export function isLatestResponse(sent: number, latest: number): boolean {
  return sent === latest;
}

/** 목록의 순번 둘: 읽기를 보낼 때마다 올리는 것과, 이 화면에서 목록을 바꿀 때마다(수정, 등록) 올리는 것. */
export interface ListCounters {
  reads: number;
  edits: number;
}

/**
 * 조용히 다시 읽은 목록을 화면에 반영해도 되는지. `sent`는 요청을 보낼 때의 순번, `now`는 지금의 순번,
 * `savingCount`는 수정의 응답을 기다리는 상품의 수다.
 * 그 뒤에 다시 읽었거나, 읽는 사이에 수정이나 등록이 있었거나, 아직 수정을 기다리는 중이면
 * 이 응답이 화면의 값보다 옛것일 수 있으므로 버린다.
 */
export function isQuietListFresh(
  sent: ListCounters,
  now: ListCounters,
  savingCount: number,
): boolean {
  return isLatestResponse(sent.reads, now.reads) && sent.edits === now.edits && savingCount === 0;
}
