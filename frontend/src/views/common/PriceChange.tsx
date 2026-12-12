import { describeChange } from './format';

interface Props {
  /** 등록 때 대비 변동. 올랐으면 양수, 내렸으면 음수, 모르면 null. */
  change: number | null;
}

/**
 * 등록 때 대비 변동: 오르면 빨간 `▲ 12,000`, 내리면 초록 `▼ 2,000`.
 * 변동이 없거나 모르면 아무것도 그리지 않는다. 글자 크기는 놓이는 자리가 정한다.
 */
export function PriceChange({ change }: Props) {
  const parts = describeChange(change);
  if (parts === null) {
    return null;
  }
  const up = parts.direction === 'up';
  return (
    <span className={up ? 'change change--up' : 'change change--down'}>
      <svg
        className="change__mark"
        viewBox="0 0 10 10"
        width="9"
        height="9"
        aria-hidden="true"
        focusable="false"
      >
        <path d={up ? 'M5 1 9.5 8.5h-9Z' : 'M5 9 .5 1.5h9Z'} />
      </svg>
      {parts.amount}
      <span className="visually-hidden">원 {up ? '올랐음' : '내렸음'}</span>
    </span>
  );
}
