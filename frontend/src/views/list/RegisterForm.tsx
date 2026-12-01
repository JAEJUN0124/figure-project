import { useRef, type FormEvent } from 'react';
import type { Registration } from '../../controllers/useRegistration';

interface Props {
  registration: Registration;
}

const ERROR_ID = 'register-error';

/** 등록 영역: 상품 주소 입력칸 하나와 등록 버튼 하나. */
export function RegisterForm({ registration }: Props) {
  const { url, pending, error, changeUrl, submit } = registration;
  const formRef = useRef<HTMLFormElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await submit();
    // 다음 주소를 붙여 넣거나 주소를 고칠 수 있게 입력칸으로 돌아간다.
    // 기다리는 동안 사용자가 다른 곳에서 작업을 시작했으면 초점을 빼앗지 않는다.
    const active = document.activeElement;
    if (active === null || active === document.body || formRef.current?.contains(active)) {
      inputRef.current?.focus();
    }
  };

  return (
    <form ref={formRef} className="register" onSubmit={handleSubmit} noValidate>
      <div className="register__row">
        <label className="visually-hidden" htmlFor="register-url">
          상품 주소
        </label>
        <input
          ref={inputRef}
          id="register-url"
          className="register__input"
          type="text"
          inputMode="url"
          name="url"
          value={url}
          onChange={(event) => changeUrl(event.target.value)}
          placeholder="상품 주소 붙여넣기"
          readOnly={pending}
          aria-invalid={error !== null}
          aria-describedby={error !== null ? ERROR_ID : undefined}
          autoComplete="off"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
        />
        <button className="register__submit" type="submit" disabled={pending}>
          {pending ? '가져오는 중' : '등록'}
        </button>
      </div>
      {error !== null && (
        <p id={ERROR_ID} className="register__error" role="alert">
          {error}
        </p>
      )}
      <p className="visually-hidden" role="status">
        {pending ? '가격을 가져오는 중입니다.' : ''}
      </p>
    </form>
  );
}
