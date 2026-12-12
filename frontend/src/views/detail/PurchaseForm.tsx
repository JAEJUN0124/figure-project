import { useLayoutEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import {
  caretAfterDigits,
  countDigits,
  formatAmountInput,
  initialPurchaseInput,
  PURCHASE_DATE_MIN,
  type PurchaseInput,
} from '../../models/purchase';
import type { Item } from '../../models/types';

interface Props {
  item: Item;
  /** 오늘 날짜(`2026-12-13`). 구매일의 상한이고, 기록이 없을 때 미리 넣어 두는 값이다. */
  today: string;
  /** 서버 응답을 기다리는 중. 그동안은 저장을 누를 수 없다. */
  saving: boolean;
  /** 입력칸 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 구매 기록을 저장한다. 성공하면 true. */
  onSave: (input: PurchaseInput) => Promise<boolean>;
  /** 값을 고치기 시작하면 실패 이유를 지운다. */
  onDismissError: () => void;
}

const AMOUNT_ID = 'purchase-amount';
const DATE_ID = 'purchase-date';
const ERROR_ID = 'purchase-error';

/** 저장된 기록이 바뀌었는지 가리는 값. */
function recordKey(item: Item): string {
  return `${item.purchase_price ?? ''}|${item.purchase_date ?? ''}`;
}

/**
 * 구매 기록 (docs/screens.md 3.2): 구매금액과 구매일 입력칸, `저장` 버튼. 상태가 보유일 때만 놓인다.
 * 적어 둔 기록이 없으면 마지막으로 수집한 가격과 오늘이 미리 들어 있고, `저장`을 눌러야 기록된다.
 * 구매금액을 비우고 저장하면 기록을 지운다.
 */
export function PurchaseForm({ item, today, saving, error, onSave, onDismissError }: Props) {
  const [input, setInput] = useState(() => initialPurchaseInput(item, today));
  const [shownRecord, setShownRecord] = useState(() => recordKey(item));
  const [submitting, setSubmitting] = useState(false);
  const amountRef = useRef<HTMLInputElement>(null);
  const dateRef = useRef<HTMLInputElement>(null);
  const submitRef = useRef<HTMLButtonElement>(null);
  /** 금액을 고쳐 적은 뒤 커서 앞에 두어야 할 숫자의 수. 고친 직후에만 값이 있다. */
  const caretDigits = useRef<number | null>(null);

  // 저장된 기록이 바뀌면(저장, 지우기, 다른 창에서의 수정) 입력칸을 그 값으로 다시 채운다.
  const currentRecord = recordKey(item);
  if (shownRecord !== currentRecord) {
    setShownRecord(currentRecord);
    setInput(initialPurchaseInput(item, today));
  }

  // 천 단위로 끊어 다시 적으면 커서가 끝으로 튄다. 치던 자리로 돌려놓는다.
  useLayoutEffect(() => {
    const digits = caretDigits.current;
    const element = amountRef.current;
    if (digits === null || element === null) {
      return;
    }
    caretDigits.current = null;
    const position = caretAfterDigits(element.value, digits);
    element.setSelectionRange(position, position);
  });

  const dismissError = () => {
    if (error !== null) {
      onDismissError();
    }
  };

  // 길이를 막지 않는다. 붙여 넣은 값을 잘라 다른 금액으로 만들지 않고, 너무 큰 금액은 저장할 때 알린다.
  const handleAmountChange = (event: ChangeEvent<HTMLInputElement>) => {
    const { value, selectionStart } = event.target;
    caretDigits.current = countDigits(value.slice(0, selectionStart ?? value.length));
    setInput((current) => ({ ...current, amount: formatAmountInput(value) }));
    dismissError();
  };

  const handleDateChange = (event: ChangeEvent<HTMLInputElement>) => {
    const { value } = event.target;
    setInput((current) => ({ ...current, date: value }));
    dismissError();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving) {
      return;
    }
    setSubmitting(true);
    // 날짜를 치다 만 값은 입력칸이 빈 값으로 알려 준다. 빈 날짜로 저장하지 않게 따로 전한다.
    const dateUnreadable = dateRef.current?.validity.badInput === true;
    await onSave({ ...input, dateUnreadable });
    setSubmitting(false);
    // 기다리는 동안 버튼이 비활성이라 버튼에 있던 초점이 사라진다. 잃었으면 버튼으로 돌려놓는다.
    requestAnimationFrame(() => {
      const active = document.activeElement;
      if (active === null || active === document.body) {
        submitRef.current?.focus();
      }
    });
  };

  return (
    <form className="purchase" aria-label="구매 기록" onSubmit={handleSubmit} noValidate>
      <div className="purchase__fields">
        <div className="purchase__field">
          <label className="purchase__label" htmlFor={AMOUNT_ID}>
            구매금액
          </label>
          <input
            ref={amountRef}
            id={AMOUNT_ID}
            className="purchase__input"
            type="text"
            inputMode="numeric"
            value={input.amount}
            onChange={handleAmountChange}
            aria-invalid={error !== null}
            aria-describedby={error !== null ? ERROR_ID : undefined}
            autoComplete="off"
            enterKeyHint="done"
          />
        </div>
        <div className="purchase__field">
          <label className="purchase__label" htmlFor={DATE_ID}>
            구매일
          </label>
          <input
            ref={dateRef}
            id={DATE_ID}
            className="purchase__input"
            type="date"
            value={input.date}
            min={PURCHASE_DATE_MIN}
            max={today}
            onChange={handleDateChange}
            aria-invalid={error !== null}
            aria-describedby={error !== null ? ERROR_ID : undefined}
          />
        </div>
        <button ref={submitRef} className="button-dark" type="submit" disabled={saving}>
          {submitting ? '저장 중' : '저장'}
        </button>
      </div>
      {error !== null && (
        <p id={ERROR_ID} className="purchase__error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
