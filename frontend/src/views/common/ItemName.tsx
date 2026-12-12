import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { NAME_MAX_LENGTH } from '../../models/types';
import { IconButton, IconLink } from './IconButton';
import { CheckIcon, CloseIcon, ExternalLinkIcon, PencilIcon } from './icons';

interface Props {
  /** 지금 이름. 고치기 시작할 때 입력칸에 넣는다. */
  name: string;
  /** 샵 상품 페이지 주소. */
  shopUrl: string;
  /** 상품명 요소의 id. 같은 줄의 다른 조작 요소가 대상을 가리킬 때 쓴다. */
  nameId: string;
  /** 서버 응답을 기다리는 중. 그동안은 고치거나 취소할 수 없다. */
  saving: boolean;
  /**
   * 고치지 않을 때 보여 줄 상품명 요소. id는 `nameId`, 클래스는 `name__text`로 준다.
   * 목록에서는 상세 화면으로 가는 링크이고, 상세 화면에서는 제목이다.
   */
  children: ReactNode;
  /** 이름을 저장한다. 성공하면 true. */
  onRename: (name: string) => Promise<boolean>;
  /** 수정을 그만둘 때 실패 이유를 지운다. */
  onDismissError: () => void;
}

/**
 * 상품명과 그 옆의 동작(이름 수정, 샵에서 보기).
 * 이름 수정을 누르면 상품명이 같은 자리에서 입력칸으로 바뀐다. Enter로 저장, Esc로 취소.
 */
export function ItemName({
  name,
  shopUrl,
  nameId,
  saving,
  children,
  onRename,
  onDismissError,
}: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(name);
  const inputRef = useRef<HTMLInputElement>(null);
  const editButtonRef = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  const inputId = `${nameId}-input`;

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    } else if (returnFocus.current) {
      returnFocus.current = false;
      editButtonRef.current?.focus();
    }
  }, [editing]);

  const startEditing = () => {
    setDraft(name);
    setEditing(true);
  };

  const stopEditing = () => {
    returnFocus.current = true;
    setEditing(false);
  };

  const cancel = () => {
    // 이미 보낸 저장은 되돌릴 수 없으므로 응답이 올 때까지 기다린다.
    if (saving) {
      return;
    }
    onDismissError();
    stopEditing();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const saved = await onRename(draft);
    if (saved) {
      stopEditing();
    } else {
      // 적은 이름을 그대로 두고 다시 고칠 수 있게 한다. 이유는 가까운 자리에 보인다.
      inputRef.current?.focus();
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      cancel();
    }
  };

  if (editing) {
    return (
      <form className="name name--editing" onSubmit={handleSubmit} noValidate>
        <span id={nameId} hidden>
          {name}
        </span>
        <label className="visually-hidden" htmlFor={inputId}>
          상품명
        </label>
        <input
          ref={inputRef}
          id={inputId}
          className="name__input"
          type="text"
          value={draft}
          maxLength={NAME_MAX_LENGTH}
          readOnly={saving}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          autoComplete="off"
          spellCheck={false}
        />
        <IconButton label="저장" strong type="submit" disabled={saving}>
          <CheckIcon />
        </IconButton>
        <IconButton label="취소" disabled={saving} onClick={cancel}>
          <CloseIcon />
        </IconButton>
      </form>
    );
  }

  return (
    <div className="name">
      {children}
      <IconButton
        ref={editButtonRef}
        label="이름 수정"
        aria-describedby={nameId}
        onClick={startEditing}
      >
        <PencilIcon />
      </IconButton>
      <IconLink label="샵에서 보기" href={shopUrl} aria-describedby={nameId}>
        <ExternalLinkIcon />
      </IconLink>
    </div>
  );
}
