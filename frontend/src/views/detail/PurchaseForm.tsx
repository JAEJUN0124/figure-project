import { useLayoutEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import {
  amountDigits,
  amountEditKind,
  editAmountInput,
  initialPurchaseInput,
  PURCHASE_DATE_MIN,
  recordedPurchaseInput,
  type PurchaseField,
  type PurchaseInput,
} from '../../models/purchase';
import type { Item } from '../../models/types';
import { focusIfLostSoon } from '../common/focus';

interface Props {
  item: Item;
  /** 오늘 날짜(`2026-12-13`). 구매일의 상한이고, 기록이 없을 때 미리 넣어 두는 값이다. */
  today: string;
  /** 서버 응답을 기다리는 중. 그동안은 저장을 누를 수 없다. */
  saving: boolean;
  /** 입력칸 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 규칙에 맞지 않는 값이 든 입력칸. 서버나 연결의 문제로 실패했으면 null. */
  errorField: PurchaseField | null;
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
 * 처음 놓일 때 적어 둔 기록이 없으면 마지막으로 수집한 가격과 오늘이 미리 들어 있고, `저장`을 눌러야
 * 기록된다. 구매금액을 비우고 저장하면 기록을 지우고, 지운 뒤에는 두 입력칸을 비워 둔다.
 */
export function PurchaseForm({
  item,
  today,
  saving,
  error,
  errorField,
  onSave,
  onDismissError,
}: Props) {
  const [input, setInput] = useState(() => initialPurchaseInput(item, today));
  const [shownRecord, setShownRecord] = useState(() => recordKey(item));
  const [submitting, setSubmitting] = useState(false);
  const amountRef = useRef<HTMLInputElement>(null);
  const dateRef = useRef<HTMLInputElement>(null);
  const submitRef = useRef<HTMLButtonElement>(null);
  /** 금액을 고쳐 적은 뒤 커서를 둘 자리. 고친 직후에만 값이 있다. */
  const pendingCaret = useRef<number | null>(null);

  // 저장된 기록이 바뀌면(저장, 지우기, 다른 창에서의 수정) 입력칸을 그 기록대로 맞춘다.
  // 기록을 지웠으면 비워 둔다. 가격과 오늘을 다시 채우면 지워지지 않은 것처럼 보인다.
  const currentRecord = recordKey(item);
  if (shownRecord !== currentRecord) {
    setShownRecord(currentRecord);
    setInput(recordedPurchaseInput(item));
  }

  // 천 단위로 끊어 다시 적으면 커서가 끝으로 튄다. 치던 자리로 돌려놓는다.
  useLayoutEffect(() => {
    const position = pendingCaret.current;
    if (position === null) {
      return;
    }
    pendingCaret.current = null;
    amountRef.current?.setSelectionRange(position, position);
  });

  const dismissError = () => {
    if (error !== null) {
      onDismissError();
    }
  };

  // 길이를 막지 않는다. 붙여 넣은 값을 잘라 다른 금액으로 만들지 않고, 너무 큰 금액은 저장할 때 알린다.
  const handleAmountChange = (event: ChangeEvent<HTMLInputElement>) => {
    const { value, selectionStart } = event.target;
    // 쉼표만 지웠는지, 점을 직접 쳤는지는 브라우저가 알려 주는 입력 종류로 가린다.
    const kind = amountEditKind((event.nativeEvent as Partial<InputEvent>).inputType);
    const edit = editAmountInput(input.amount, value, selectionStart ?? value.length, kind);
    pendingCaret.current = edit.caret;
    setInput((current) => ({ ...current, amount: edit.value }));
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
    const saved = await onSave({ ...input, dateUnreadable });
    setSubmitting(false);
    // 구매금액을 비우고 저장한 것은 기록을 지운 것이다. 미리 넣어 둔 날짜가 남아 있어도 함께 비운다.
    if (saved && amountDigits(input.amount) === '') {
      setInput({ amount: '', date: '' });
    }
    // 기다리는 동안 버튼이 비활성이라 버튼에 있던 초점이 사라진다. 잃었으면 버튼으로 돌려놓는다.
    focusIfLostSoon(() => submitRef.current);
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
            aria-invalid={errorField === 'amount'}
            aria-describedby={errorField === 'amount' ? ERROR_ID : undefined}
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
            aria-invalid={errorField === 'date'}
            aria-describedby={errorField === 'date' ? ERROR_ID : undefined}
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
