import { useCallback, useState } from 'react';

/** 방금 끝난 동작의 결과. 화면 읽기 프로그램에 알리는 데 쓴다. */
export interface Notice {
  text: string;
  /** 알릴 때마다 커진다. 같은 문장을 거듭 알려도 화면이 새로 알린 것으로 다룰 수 있다. */
  seq: number;
}

export interface Announcer {
  notice: Notice;
  /** 문장을 알린다. 바로 앞과 같은 문장이어도 다시 알린다. */
  announce: (text: string) => void;
  /** 남아 있는 문장을 치운다. 화면이 숨겨질 때 써서, 다시 보일 때 옛 문장을 읽지 않게 한다. */
  clear: () => void;
}

const SILENT: Notice = { text: '', seq: 0 };

/** 화면 읽기 프로그램에 알릴 문장을 맡는다. */
export function useNotice(): Announcer {
  const [notice, setNotice] = useState(SILENT);

  const announce = useCallback((text: string) => {
    setNotice((current) => ({ text, seq: current.seq + 1 }));
  }, []);

  const clear = useCallback(() => {
    setNotice((current) => (current.text === '' ? current : { text: '', seq: current.seq + 1 }));
  }, []);

  return { notice, announce, clear };
}
