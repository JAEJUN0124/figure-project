import { useRef, type FormEvent, type KeyboardEvent } from 'react';
import type { Registration } from '../../controllers/useRegistration';
import { SearchResultList } from './SearchResultList';

interface Props {
  registration: Registration;
}

const ERROR_ID = 'register-error';

function submitLabel({ busy, kind }: Registration): string {
  if (busy === 'registering') {
    return '가져오는 중';
  }
  if (busy === 'searching') {
    return '검색 중';
  }
  return kind === 'address' ? '등록' : '검색';
}

function statusText(busy: Registration['busy']): string {
  if (busy === 'registering' || busy === 'adding') {
    return '가격을 가져오는 중입니다.';
  }
  return busy === 'searching' ? '샵에서 찾는 중입니다.' : '';
}

/**
 * 등록 영역: 입력칸 하나와 버튼 하나. 상품 주소를 넣으면 바로 등록하고,
 * 이름을 넣으면 샵에서 찾아 결과를 입력칸 아래에 펼친다.
 */
export function RegisterForm({ registration }: Props) {
  const { value, busy, addingNo, error, search, changeValue, submit, addHit, closeSearch } =
    registration;
  const formRef = useRef<HTMLFormElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  // 입력칸의 값으로 일하는 동안에는 값을 고칠 수 없다.
  const inputLocked = busy === 'registering' || busy === 'searching';

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await submit();
    // 다음 값을 넣거나 고칠 수 있게 입력칸으로 돌아간다.
    // 기다리는 동안 사용자가 다른 곳에서 작업을 시작했으면 초점을 빼앗지 않는다.
    const active = document.activeElement;
    if (active === null || active === document.body || formRef.current?.contains(active)) {
      inputRef.current?.focus();
    }
  };

  const handleClose = () => {
    closeSearch();
    inputRef.current?.focus();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.key === 'Escape' && search !== null) {
      event.preventDefault();
      handleClose();
    }
  };

  return (
    // 폼 안 어디서든 Esc로 검색 결과를 닫는다. 키 입력은 안쪽의 입력칸과 버튼에서 올라온다.
    <form
      ref={formRef}
      className="register"
      onSubmit={handleSubmit}
      onKeyDown={handleKeyDown}
      noValidate
    >
      <div className="register__row">
        <label className="visually-hidden" htmlFor="register-input">
          상품 이름 또는 주소
        </label>
        <input
          ref={inputRef}
          id="register-input"
          className="register__input"
          type="text"
          name="query"
          value={value}
          onChange={(event) => changeValue(event.target.value)}
          placeholder="상품 이름 검색 또는 주소 붙여넣기"
          readOnly={inputLocked}
          aria-invalid={error !== null}
          aria-describedby={error !== null ? ERROR_ID : undefined}
          enterKeyHint="search"
          autoComplete="off"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
        />
        <button className="register__submit" type="submit" disabled={busy !== 'idle'}>
          {submitLabel(registration)}
        </button>
      </div>
      {error !== null && (
        <p id={ERROR_ID} className="register__error" role="alert">
          {error}
        </p>
      )}
      {search !== null && search.results.length === 0 && (
        <p className="search__empty">검색 결과가 없습니다</p>
      )}
      {search !== null && search.results.length > 0 && (
        <SearchResultList
          search={search}
          addingNo={addingNo}
          locked={busy !== 'idle'}
          onAdd={addHit}
          onClose={handleClose}
        />
      )}
      <p className="visually-hidden" role="status">
        {statusText(busy)}
      </p>
    </form>
  );
}
