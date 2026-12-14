import { useLayoutEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import {
  amountEditKind,
  editAmountInput,
  prefilledAmount,
  PURCHASE_DATE_MIN,
  type AmountEdit,
  type PurchaseField,
  type PurchaseInput,
} from '../../models/purchase';
import type { Item, Purchase } from '../../models/types';
import { focusIfLostSoon } from '../common/focus';
import { formatAmount, formatDottedDate } from '../common/format';
import { IconButton } from '../common/IconButton';
import { CloseIcon } from '../common/icons';

interface Props {
  item: Item;
  /** 적어 둔 결제. 낸 날이 이른 것이 앞에 온다. */
  purchases: readonly Purchase[];
  /** 오늘 날짜(`2026-12-13`). 결제일의 상한이고, 미리 넣어 두는 값이다. */
  today: string;
  /** 서버 응답을 기다리는 중. 그동안은 추가를 누를 수 없다. */
  saving: boolean;
  /** 입력칸 아래에 보여 줄 실패 이유. */
  error: string | null;
  /** 규칙에 맞지 않는 값이 든 입력칸. 서버나 연결의 문제로 실패했으면 null. */
  errorField: PurchaseField | null;
  /** 결제 기록을 하나 더한다. 성공하면 true. */
  onAdd: (input: PurchaseInput) => Promise<boolean>;
  /** 결제 기록을 하나 지운다. 성공하면 true. */
  onRemove: (purchaseId: number) => Promise<boolean>;
  /** 값을 고치기 시작하면 실패 이유를 지운다. */
  onDismissError: () => void;
}

const AMOUNT_ID = 'purchase-amount';
const DATE_ID = 'purchase-date';
const ERROR_ID = 'purchase-error';
const REMOVE_LABEL = '결제 기록 지우기';

/**
 * 결제 기록 (docs/screens.md 3.2): 적어 둔 결제의 줄과, 그 아래에 더하는 줄(결제금액, 결제일, `추가`).
 * 상태가 예약이나 보유일 때만 놓인다. 결제금액에는 남은 금액이, 결제일에는 오늘이 미리 들어 있고,
 * `추가`를 눌러야 기록된다. 지우기는 한 번 눌러 바로 지운다.
 */
export function Payments({
  item,
  purchases,
  today,
  saving,
  error,
  errorField,
  onAdd,
  onRemove,
  onDismissError,
}: Props) {
  // 고쳐 적기 전에는 null이다. 그동안은 미리 넣어 두는 값(남은 금액, 오늘)을 보여 주고,
  // 그 값은 수량이나 결제 기록이 바뀌면 따라 바뀐다.
  // 금액은 고칠 때마다 새 객체로 둔다. 값이 그대로인 고침(쉼표나 글자를 친 것)에도 다시 그려져,
  // 입력칸에 들어간 글자가 치워지고 커서가 제자리에 놓인다.
  const [amountEdit, setAmountEdit] = useState<AmountEdit | null>(null);
  const [typedDate, setTypedDate] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const amountRef = useRef<HTMLInputElement>(null);
  const dateRef = useRef<HTMLInputElement>(null);
  const submitRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const amount = amountEdit?.value ?? prefilledAmount(item);
  const date = typedDate ?? today;

  // 입력칸의 글자를 다시 적으면 커서가 끝으로 튄다. 치던 자리로 돌려놓는다.
  // 금액을 고친 바로 그 그리기에서만 한다. 다른 까닭으로 다시 그릴 때는 커서를 건드리지 않는다.
  useLayoutEffect(() => {
    const input = amountRef.current;
    if (amountEdit === null || input === null) {
      return;
    }
    // 값이 그대로인 고침이면 입력칸에는 방금 친 글자가 아직 남아 있을 수 있다. 먼저 치우고 커서를 둔다.
    // 나중에 치워지면 그때 커서가 다시 끝으로 간다.
    if (input.value !== amountEdit.value) {
      input.value = amountEdit.value;
    }
    input.setSelectionRange(amountEdit.caret, amountEdit.caret);
  }, [amountEdit]);

  const dismissError = () => {
    if (error !== null) {
      onDismissError();
    }
  };

  // 길이를 막지 않는다. 붙여 넣은 값을 잘라 다른 금액으로 만들지 않고, 너무 큰 금액은 더할 때 알린다.
  const handleAmountChange = (event: ChangeEvent<HTMLInputElement>) => {
    const { value, selectionStart } = event.target;
    // 쉼표만 지웠는지, 점을 직접 쳤는지는 브라우저가 알려 주는 입력 종류로 가린다.
    const kind = amountEditKind((event.nativeEvent as Partial<InputEvent>).inputType);
    setAmountEdit(editAmountInput(amount, value, selectionStart ?? value.length, kind));
    dismissError();
  };

  const handleDateChange = (event: ChangeEvent<HTMLInputElement>) => {
    setTypedDate(event.target.value);
    dismissError();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving) {
      return;
    }
    setAdding(true);
    // 날짜를 치다 만 값은 입력칸이 빈 값으로 알려 준다. 빈 날짜와 가려서 전한다.
    const dateUnreadable = dateRef.current?.validity.badInput === true;
    const added = await onAdd({ amount, date, dateUnreadable });
    setAdding(false);
    if (added) {
      // 결제금액은 새로 셈한 남은 금액으로(없으면 빈칸으로) 돌아간다. 결제일은 적은 대로 둔다.
      setAmountEdit(null);
    }
    // 기다리는 동안 버튼이 비활성이라 버튼에 있던 초점이 사라진다. 잃었으면 버튼으로 돌려놓는다.
    focusIfLostSoon(() => submitRef.current);
  };

  const handleRemove = async (purchaseId: number, index: number) => {
    const removed = await onRemove(purchaseId);
    if (removed) {
      // 누른 버튼이 줄과 함께 사라진다. 잃은 초점은 그 자리에 올라온 줄의 버튼으로,
      // 마지막 줄이었으면 그 앞 줄로, 줄이 없으면 결제금액 입력칸으로 옮긴다.
      focusIfLostSoon(() => {
        const buttons = listRef.current?.querySelectorAll('button');
        return buttons?.[index] ?? buttons?.[index - 1] ?? amountRef.current;
      });
    }
  };

  return (
    <section className="payments" aria-label="결제 기록">
      {purchases.length > 0 && (
        <ul ref={listRef} className="payments__list" role="list">
          {purchases.map((purchase, index) => {
            const dateId = `purchase-${purchase.id}-date`;
            const amountId = `purchase-${purchase.id}-amount`;
            return (
              <li key={purchase.id} className="payment">
                <span id={dateId} className="payment__date">
                  {formatDottedDate(purchase.date)}
                </span>
                <span id={amountId} className="payment__amount">
                  {formatAmount(purchase.amount)}
                  <span className="price__unit">원</span>
                </span>
                {/* 이름이 줄마다 같으므로, 어느 결제인지는 그 줄의 날짜와 금액으로 알린다. */}
                <IconButton
                  label={REMOVE_LABEL}
                  aria-describedby={`${dateId} ${amountId}`}
                  onClick={() => handleRemove(purchase.id, index)}
                >
                  <CloseIcon />
                </IconButton>
              </li>
            );
          })}
        </ul>
      )}
      <form className="purchase" aria-label="결제 추가" onSubmit={handleSubmit} noValidate>
        <div className="purchase__fields">
          <div className="purchase__field">
            <label className="purchase__label" htmlFor={AMOUNT_ID}>
              결제금액
            </label>
            <input
              ref={amountRef}
              id={AMOUNT_ID}
              className="purchase__input"
              type="text"
              inputMode="numeric"
              value={amount}
              onChange={handleAmountChange}
              aria-invalid={errorField === 'amount'}
              aria-describedby={errorField === 'amount' ? ERROR_ID : undefined}
              autoComplete="off"
              enterKeyHint="done"
            />
          </div>
          <div className="purchase__field">
            <label className="purchase__label" htmlFor={DATE_ID}>
              결제일
            </label>
            <input
              ref={dateRef}
              id={DATE_ID}
              className="purchase__input"
              type="date"
              value={date}
              min={PURCHASE_DATE_MIN}
              max={today}
              onChange={handleDateChange}
              aria-invalid={errorField === 'date'}
              aria-describedby={errorField === 'date' ? ERROR_ID : undefined}
            />
          </div>
          <button ref={submitRef} className="button-dark" type="submit" disabled={saving}>
            {adding ? '추가 중' : '추가'}
          </button>
        </div>
        {error !== null && (
          <p id={ERROR_ID} className="purchase__error" role="alert">
            {error}
          </p>
        )}
      </form>
    </section>
  );
}
