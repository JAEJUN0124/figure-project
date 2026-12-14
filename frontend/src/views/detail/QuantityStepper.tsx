import { useRef } from 'react';
import { QUANTITY_MAX, QUANTITY_MIN } from '../../models/types';
import { focusIfLostSoon } from '../common/focus';
import { IconButton } from '../common/IconButton';
import { MinusIcon, PlusIcon } from '../common/icons';

interface Props {
  quantity: number;
  /** 수량을 바꾼다. 서버 응답을 받은 뒤 화면에 반영된다. 성공하면 true. */
  onChange: (quantity: number) => Promise<boolean>;
}

/**
 * 수량 조절 (docs/screens.md 3장): `−`와 `+` 사이에 `2개`. 누를 때마다 1씩 바뀐다.
 * 1개일 때 `−`, 99개일 때 `+`는 누를 수 없다.
 */
export function QuantityStepper({ quantity, onChange }: Props) {
  const minusRef = useRef<HTMLButtonElement>(null);
  const plusRef = useRef<HTMLButtonElement>(null);

  const step = async (delta: 1 | -1) => {
    const changed = await onChange(quantity + delta);
    if (changed) {
      // 끝 값에 닿으면 누른 버튼이 비활성이 되어 초점이 사라진다. 잃었으면 반대쪽 버튼으로 옮긴다.
      focusIfLostSoon(() => (delta === 1 ? minusRef.current : plusRef.current));
    }
  };

  return (
    <div className="quantity" role="group" aria-label="수량">
      <IconButton
        ref={minusRef}
        label="수량 줄이기"
        disabled={quantity <= QUANTITY_MIN}
        onClick={() => step(-1)}
      >
        <MinusIcon />
      </IconButton>
      <span className="quantity__value">{quantity}개</span>
      <IconButton
        ref={plusRef}
        label="수량 늘리기"
        disabled={quantity >= QUANTITY_MAX}
        onClick={() => step(1)}
      >
        <PlusIcon />
      </IconButton>
    </div>
  );
}
