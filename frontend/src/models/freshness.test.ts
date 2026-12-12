import { describe, expect, it } from 'vitest';
import { isLatestResponse, isQuietListFresh, revisitAction } from './freshness';

describe('revisitAction', () => {
  it('처음 읽는 중이면 그 응답을 기다린다', () => {
    expect(revisitAction('loading')).toBe('wait');
    expect(revisitAction('loading', true)).toBe('wait');
  });

  it('읽지 못한 채였으면 처음부터 다시 읽는다', () => {
    expect(revisitAction('failed')).toBe('reload');
  });

  it('값이 보이고 있으면 조용히 읽는다', () => {
    expect(revisitAction('ready')).toBe('quiet');
  });

  it('수정의 응답을 기다리는 중이면 읽지 않는다', () => {
    expect(revisitAction('ready', true)).toBe('wait');
  });

  it('없는 상품이라는 답을 받았으면 다시 묻지 않는다', () => {
    expect(revisitAction('missing')).toBe('wait');
  });
});

describe('isLatestResponse', () => {
  it('가장 나중에 보낸 요청의 응답만 반영한다', () => {
    // 요청 둘을 잇달아 보냈다. 순번은 1, 2.
    let latest = 0;
    const first = ++latest;
    const second = ++latest;

    // 먼저 보낸 요청의 응답이 늦게 와도 버린다.
    expect(isLatestResponse(second, latest)).toBe(true);
    expect(isLatestResponse(first, latest)).toBe(false);
  });

  it('읽는 사이에 수정을 보냈으면 그 읽기의 응답은 버린다', () => {
    // 상세 화면: 조용히 읽기를 보낸 뒤 이름을 고쳤다. 수정도 순번을 올린다.
    let latest = 0;
    const quietRead = ++latest;
    latest += 1; // 수정

    expect(isLatestResponse(quietRead, latest)).toBe(false);
  });

  it('통계: 수집을 다시 켠 뒤에 온, 켜기 전의 읽기는 버리고 켠 뒤의 읽기만 반영한다', () => {
    let latest = 0;
    const beforeResume = ++latest;
    latest += 1; // 다시 켜기의 응답을 받음
    const afterResume = ++latest;

    expect(isLatestResponse(beforeResume, latest)).toBe(false);
    expect(isLatestResponse(afterResume, latest)).toBe(true);
  });
});

describe('isQuietListFresh', () => {
  /** 목록 화면의 순번을 흉내 낸다. */
  function listScreen() {
    const now = { reads: 0, edits: 0 };
    let saving = 0;
    return {
      /** 조용히 읽기를 보낸다. 보낼 때의 순번을 돌려준다. */
      read() {
        now.reads += 1;
        return { ...now };
      },
      /** 수정을 보낸다. */
      startSave() {
        saving += 1;
        now.edits += 1;
      },
      /** 수정의 응답을 받는다. 성공했을 때만 목록이 바뀐다. */
      finishSave(succeeded: boolean) {
        saving -= 1;
        if (succeeded) {
          now.edits += 1;
        }
      },
      /** 등록한 상품을 목록에 넣는다. */
      register() {
        now.edits += 1;
      },
      fresh(sent: { reads: number; edits: number }) {
        return isQuietListFresh(sent, now, saving);
      },
    };
  }

  it('읽는 사이에 아무 일도 없었으면 반영한다', () => {
    const screen = listScreen();
    const sent = screen.read();

    expect(screen.fresh(sent)).toBe(true);
  });

  it('그 뒤에 다시 읽었으면 먼저 보낸 것의 응답은 버린다', () => {
    const screen = listScreen();
    const first = screen.read();
    const second = screen.read();

    expect(screen.fresh(first)).toBe(false);
    expect(screen.fresh(second)).toBe(true);
  });

  it('수정의 응답을 기다리는 동안에 온 응답은 버린다', () => {
    const screen = listScreen();
    const sent = screen.read();
    screen.startSave();

    expect(screen.fresh(sent)).toBe(false);
  });

  it('읽는 사이에 수정이 시작되고 끝났으면 버린다', () => {
    // 읽기가 서버에 닿은 것이 수정의 앞인지 뒤인지 알 수 없다.
    const screen = listScreen();
    const sent = screen.read();
    screen.startSave();
    screen.finishSave(true);

    expect(screen.fresh(sent)).toBe(false);
  });

  it('수정을 기다리는 중에 보낸 읽기는, 수정이 성공으로 끝난 뒤에 와도 버린다', () => {
    const screen = listScreen();
    screen.startSave();
    const sent = screen.read();
    screen.finishSave(true);

    expect(screen.fresh(sent)).toBe(false);
  });

  it('수정이 실패로 끝났으면 서버의 값은 그대로이므로, 그 사이에 보낸 읽기를 반영한다', () => {
    const screen = listScreen();
    screen.startSave();
    const sent = screen.read();
    screen.finishSave(false);

    expect(screen.fresh(sent)).toBe(true);
  });

  it('읽는 사이에 상품을 등록했으면 버린다. 반영하면 방금 등록한 줄이 사라진다', () => {
    const screen = listScreen();
    const sent = screen.read();
    screen.register();

    expect(screen.fresh(sent)).toBe(false);
  });

  it('수정이 끝난 뒤에 보낸 읽기는 반영한다', () => {
    const screen = listScreen();
    screen.startSave();
    screen.finishSave(true);
    screen.register();
    const sent = screen.read();

    expect(screen.fresh(sent)).toBe(true);
  });

  it('여러 줄을 함께 고치는 중이면 모두 끝날 때까지 버린다', () => {
    const screen = listScreen();
    screen.startSave();
    screen.startSave();
    const sent = screen.read();
    screen.finishSave(false);

    expect(screen.fresh(sent)).toBe(false);
  });
});
