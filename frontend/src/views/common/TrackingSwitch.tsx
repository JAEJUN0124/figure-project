import { Switch } from './Switch';

interface Props {
  checked: boolean;
  /** 스위치의 이름. 화면에 글자가 없으므로 대상까지 담아 준다. 예: `상품명 가격 추적` */
  label: string;
  onChange: (checked: boolean) => void;
}

/** 가격 추적을 켜고 끄는 스위치. 눌러도 바로 바뀌지 않고, 서버 응답을 받은 값으로 다시 그려진다. */
export function TrackingSwitch({ checked, label, onChange }: Props) {
  return <Switch checked={checked} label={label} hint="가격 추적" onChange={onChange} />;
}
