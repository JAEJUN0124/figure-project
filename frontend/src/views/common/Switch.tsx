interface Props {
  checked: boolean;
  /** 스위치의 이름. 화면에 글자가 없는 자리에서는 대상까지 담아 준다. 예: `상품명 가격 추적` */
  label: string;
  /** 마우스를 올렸을 때 뜨는 말의 앞부분. 뒤에 `켜짐`이나 `꺼짐`이 붙는다. 예: `가격 추적` */
  hint: string;
  onChange: (checked: boolean) => void;
}

/** 켜고 끄는 스위치. 켜지면 초록이다. 눌러도 바로 바뀌지 않고, 서버 응답을 받은 값으로 다시 그려진다. */
export function Switch({ checked, label, hint, onChange }: Props) {
  return (
    <button
      className="switch"
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      title={`${hint} ${checked ? '켜짐' : '꺼짐'}`}
      onClick={() => onChange(!checked)}
    >
      <span className="switch__track">
        <span className="switch__thumb" />
      </span>
    </button>
  );
}
