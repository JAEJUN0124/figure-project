// 그래프의 모양을 계산할 때 함께 쓰는 셈 (priceChart.ts, spendingChart.ts).

/** 좌표는 소수 첫째 자리까지만 쓴다. */
export function roundCoord(value: number): number {
  return Math.round(value * 10) / 10;
}

/**
 * 금액(`300,000`)을 적은 글자의 너비 어림. 글꼴을 재지 않고 숫자 하나와 쉼표 하나의 너비로 셈한다.
 * 글자 크기마다 너비가 다르므로 부르는 쪽이 넉넉히 잡은 값을 준다.
 */
export function amountTextWidth(amount: number, digitWidth: number, commaWidth: number): number {
  const digits = String(Math.abs(Math.round(amount))).length;
  return digits * digitWidth + Math.floor((digits - 1) / 3) * commaWidth;
}
