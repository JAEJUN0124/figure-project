import { useCallback, useRef, useState } from 'react';
import { toErrorMessage } from '../models/apiError';
import { registerItem } from '../models/itemsApi';
import type { Item } from '../models/types';

interface Options {
  /** 등록에 성공했을 때. */
  onRegistered: (item: Item) => void;
  /** 서버에 요청을 보낸 뒤 성공이든 실패든 끝났을 때. 실패한 등록도 샵 요청을 쓸 수 있다. */
  onSettled: () => void;
}

export interface Registration {
  url: string;
  /** 서버가 샵에서 상품 정보를 가져오는 중. 10여 초 걸릴 수 있다. */
  pending: boolean;
  /** 입력칸 아래에 보여 줄 실패 이유. */
  error: string | null;
  changeUrl: (value: string) => void;
  /** 등록을 요청한다. 성공하면 true. */
  submit: () => Promise<boolean>;
}

/** 등록 영역의 상태와 동작. */
export function useRegistration({ onRegistered, onSettled }: Options): Registration {
  const [url, setUrl] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pendingRef = useRef(false);

  const changeUrl = useCallback((value: string) => {
    setUrl(value);
    setError(null);
  }, []);

  const submit = useCallback(async (): Promise<boolean> => {
    if (pendingRef.current) {
      return false;
    }
    const trimmed = url.trim();
    if (trimmed === '') {
      setError('상품 주소를 붙여 넣어 주세요.');
      return false;
    }

    pendingRef.current = true;
    setPending(true);
    setError(null);
    try {
      const item = await registerItem(trimmed);
      setUrl('');
      onRegistered(item);
      return true;
    } catch (caught) {
      // 입력한 주소는 그대로 둔다.
      setError(toErrorMessage(caught));
      return false;
    } finally {
      pendingRef.current = false;
      setPending(false);
      onSettled();
    }
  }, [url, onRegistered, onSettled]);

  return { url, pending, error, changeUrl, submit };
}
