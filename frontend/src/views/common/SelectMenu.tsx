import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent,
} from 'react';
import { CheckIcon, ChevronDownIcon } from './icons';
import { placeMenu, type MenuPlacement } from './menuPlacement';

export interface SelectMenuOption<T extends string> {
  value: T;
  label: string;
}

const DEFAULT_PLACEMENT: MenuPlacement = { up: false, end: false };

interface Props<T extends string> {
  /** 고르는 것의 이름. 예: 상태 */
  label: string;
  options: readonly SelectMenuOption<T>[];
  value: T;
  /** 이 메뉴가 다루는 대상(상품명)을 담은 요소의 id. */
  describedBy?: string;
  className?: string;
  /**
   * 메뉴를 버튼의 어느 끝에 맞춰 펼지. 줄의 오른쪽 끝에 놓인 버튼은 `end`로 두어 메뉴가 본문 폭을
   * 넘지 않게 한다. 주지 않으면 왼쪽 끝에 맞추고, 화면 오른쪽을 넘을 때만 오른쪽 끝에 맞춘다.
   */
  align?: 'end';
  onChange: (value: T) => void;
}

/**
 * 여러 값 중 하나를 고르는 메뉴. 지금 값이 글자 버튼으로 보이고, 누르면 검은 메뉴가 뜬다.
 * 위아래 화살표와 Home·End로 옮기고 Enter나 Space로 고른다. Esc는 고르지 않고 닫는다.
 */
export function SelectMenu<T extends string>({
  label,
  options,
  value,
  describedBy,
  className,
  align,
  onChange,
}: Props<T>) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [placement, setPlacement] = useState(DEFAULT_PLACEMENT);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const baseId = useId();
  const listId = `${baseId}-list`;
  const optionId = (index: number) => `${baseId}-option-${index}`;

  const selectedIndex = options.findIndex((option) => option.value === value);
  const selected = options[selectedIndex];
  const lastIndex = options.length - 1;

  // 열 때마다 버튼의 자리를 재서, 메뉴가 화면 아래나 오른쪽으로 넘치지 않는 쪽으로 편다.
  useLayoutEffect(() => {
    const list = listRef.current;
    const button = buttonRef.current;
    if (!open || list === null || button === null) {
      return;
    }
    setPlacement(
      placeMenu(
        button.getBoundingClientRect(),
        { width: list.offsetWidth, height: list.offsetHeight },
        // 세로 스크롤바의 자리는 화면 너비에서 뺀다.
        { width: document.documentElement.clientWidth, height: window.innerHeight },
      ),
    );
  }, [open]);

  useEffect(() => {
    if (open) {
      listRef.current?.focus();
      listRef.current?.scrollIntoView({ block: 'nearest' });
    }
  }, [open]);

  const openMenu = () => {
    setActiveIndex(Math.max(selectedIndex, 0));
    setOpen(true);
  };

  const closeMenu = () => {
    setOpen(false);
    buttonRef.current?.focus();
  };

  const choose = (index: number) => {
    const option = options[index];
    closeMenu();
    if (option !== undefined && option.value !== value) {
      onChange(option.value);
    }
  };

  const handleButtonKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (!open && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
      event.preventDefault();
      openMenu();
    }
  };

  const handleListKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    switch (event.key) {
      case 'ArrowDown':
        setActiveIndex((index) => Math.min(index + 1, lastIndex));
        break;
      case 'ArrowUp':
        setActiveIndex((index) => Math.max(index - 1, 0));
        break;
      case 'Home':
        setActiveIndex(0);
        break;
      case 'End':
        setActiveIndex(lastIndex);
        break;
      case 'Enter':
      case ' ':
        choose(activeIndex);
        break;
      case 'Escape':
        closeMenu();
        break;
      case 'Tab':
        // 초점을 버튼으로 돌려놓으면 브라우저가 거기서부터 다음 요소로 옮긴다.
        closeMenu();
        return;
      default:
        return;
    }
    event.preventDefault();
  };

  // 메뉴 밖을 누르거나 초점이 밖으로 나가면 닫는다.
  const handleListBlur = (event: FocusEvent<HTMLUListElement>) => {
    // 다른 창으로 넘어간 것이면 그대로 둔다. 돌아오면 브라우저가 초점을 메뉴에 돌려놓는다.
    if (!document.hasFocus()) {
      return;
    }
    if (!rootRef.current?.contains(event.relatedTarget)) {
      setOpen(false);
    }
  };

  return (
    <div ref={rootRef} className={className === undefined ? 'menu' : `menu ${className}`}>
      <button
        ref={buttonRef}
        className="menu__button"
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-label={`${label}: ${selected?.label ?? ''}`}
        aria-describedby={describedBy}
        // 열린 채로 버튼을 누르면 초점이 빠지며 닫혔다가 다시 열리므로, 초점 이동을 막는다.
        onMouseDown={(event) => {
          if (open) {
            event.preventDefault();
          }
        }}
        onClick={open ? closeMenu : openMenu}
        onKeyDown={handleButtonKeyDown}
      >
        {selected?.label}
        <ChevronDownIcon />
      </button>
      {open && (
        <ul
          ref={listRef}
          id={listId}
          className={`menu__list${placement.up ? ' menu__list--up' : ''}${
            placement.end || align === 'end' ? ' menu__list--end' : ''
          }`}
          role="listbox"
          tabIndex={-1}
          aria-label={label}
          aria-activedescendant={optionId(activeIndex)}
          onKeyDown={handleListKeyDown}
          onBlur={handleListBlur}
        >
          {options.map((option, index) => (
            <li
              key={option.value}
              id={optionId(index)}
              className={index === activeIndex ? 'menu__option is-active' : 'menu__option'}
              role="option"
              aria-selected={index === selectedIndex}
              onMouseEnter={() => setActiveIndex(index)}
              onClick={() => choose(index)}
            >
              {option.label}
              {index === selectedIndex && <CheckIcon />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
