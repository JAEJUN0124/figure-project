import { useCallback, useRef, useState } from 'react';
import { ApiError, toErrorMessage } from '../models/apiError';
import { registerItem } from '../models/itemsApi';
import { classifyInput, normalizeKeyword, type InputKind } from '../models/registerInput';
import { searchProducts } from '../models/searchApi';
import { markRegistered } from '../models/searchResults';
import {
  SEARCH_KEYWORD_MAX_LENGTH,
  type Item,
  type SearchHit,
  type SearchResults,
} from '../models/types';

interface Options {
  /** 등록에 성공했을 때. */
  onRegistered: (item: Item) => void;
  /** 서버에 요청을 보낸 뒤 성공이든 실패든 끝났을 때. 실패한 요청도 샵 요청을 쓸 수 있다. */
  onSettled: () => void;
  /** 화면 읽기 프로그램에 알릴 문장. */
  announce: (message: string) => void;
}

/**
 * 지금 하고 있는 일. 한 번에 하나만 한다.
 * - registering: 입력칸의 주소로 등록 중
 * - searching: 샵에서 이름으로 찾는 중
 * - adding: 검색 결과에서 고른 상품을 등록 중
 */
export type RegistrationBusy = 'idle' | 'registering' | 'searching' | 'adding';

export interface Registration {
  /** 입력칸의 값. 상품 주소이거나 검색어다. */
  value: string;
  kind: InputKind;
  busy: RegistrationBusy;
  /** 검색 결과에서 등록 중인 상품의 번호. */
  addingNo: number | null;
  /** 입력칸 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 펼쳐 둔 검색 결과. 닫혀 있으면 null. */
  search: SearchResults | null;
  changeValue: (value: string) => void;
  /** 주소면 등록하고, 아니면 검색한다. 성공하면 true. */
  submit: () => Promise<boolean>;
  /** 검색 결과의 한 줄을 등록한다. 성공하면 true. */
  addHit: (hit: SearchHit) => Promise<boolean>;
  /** 지운 상품이 검색 결과에 있으면 `등록됨`을 풀어 다시 등록할 수 있게 한다. */
  forgetRegistered: (productNo: number) => void;
  closeSearch: () => void;
}

/** 등록 영역의 상태와 동작: 주소로 등록, 이름으로 검색, 검색 결과에서 등록. */
export function useRegistration({ onRegistered, onSettled, announce }: Options): Registration {
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState<RegistrationBusy>('idle');
  const [addingNo, setAddingNo] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState<SearchResults | null>(null);
  const busyRef = useRef(false);

  const kind = classifyInput(value);

  const changeValue = useCallback((next: string) => {
    setValue(next);
    setError(null);
    // `검색 결과가 없습니다`는 검색어를 고치기 시작하면 치운다. 결과가 있으면 그대로 둔다.
    setSearch((current) => (current !== null && current.results.length === 0 ? null : current));
  }, []);

  const closeSearch = useCallback(() => {
    setSearch(null);
    setError(null);
  }, []);

  const forgetRegistered = useCallback((productNo: number) => {
    setSearch((current) => markRegistered(current, productNo, false));
  }, []);

  const begin = useCallback((next: RegistrationBusy): boolean => {
    if (busyRef.current) {
      return false;
    }
    busyRef.current = true;
    setBusy(next);
    setError(null);
    return true;
  }, []);

  const finish = useCallback(() => {
    busyRef.current = false;
    setBusy('idle');
    setAddingNo(null);
    onSettled();
  }, [onSettled]);

  const submit = useCallback(async (): Promise<boolean> => {
    if (busyRef.current) {
      return false;
    }
    const inputKind = classifyInput(value);
    if (inputKind === 'empty') {
      setError('상품 이름이나 주소를 넣어 주세요.');
      return false;
    }

    if (inputKind === 'address') {
      if (!begin('registering')) {
        return false;
      }
      try {
        const item = await registerItem(value.trim());
        setValue('');
        setSearch((current) => markRegistered(current, item.product_no, true));
        onRegistered(item);
        return true;
      } catch (caught) {
        // 입력한 주소는 그대로 둔다.
        setError(toErrorMessage(caught));
        return false;
      } finally {
        finish();
      }
    }

    const keyword = normalizeKeyword(value);
    if (keyword.length > SEARCH_KEYWORD_MAX_LENGTH) {
      setError(`검색어는 ${SEARCH_KEYWORD_MAX_LENGTH}자까지 넣을 수 있습니다.`);
      return false;
    }
    if (!begin('searching')) {
      return false;
    }
    try {
      const found = await searchProducts(keyword);
      setSearch(found);
      announce(
        found.results.length === 0
          ? '검색 결과가 없습니다.'
          : `검색 결과 ${found.results.length}개를 불러왔습니다.`,
      );
      return true;
    } catch (caught) {
      // 실패한 검색 위에 앞선 검색의 결과를 남겨 두지 않는다.
      setSearch(null);
      setError(toErrorMessage(caught));
      return false;
    } finally {
      finish();
    }
  }, [value, begin, finish, onRegistered, announce]);

  const addHit = useCallback(
    async (hit: SearchHit): Promise<boolean> => {
      if (hit.registered || !begin('adding')) {
        return false;
      }
      setAddingNo(hit.product_no);
      try {
        const item = await registerItem(hit.shop_url);
        setSearch((current) => markRegistered(current, item.product_no, true));
        onRegistered(item);
        return true;
      } catch (caught) {
        // 다른 창에서 먼저 등록한 상품이면 이 줄도 등록된 것으로 보여 준다.
        if (caught instanceof ApiError && caught.code === 'duplicate_item') {
          setSearch((current) => markRegistered(current, hit.product_no, true));
        }
        setError(toErrorMessage(caught));
        return false;
      } finally {
        finish();
      }
    },
    [begin, finish, onRegistered],
  );

  return {
    value,
    kind,
    busy,
    addingNo,
    error,
    search,
    changeValue,
    submit,
    addHit,
    forgetRegistered,
    closeSearch,
  };
}
