import { describe, expect, it } from 'vitest';
import { buildSpendingChart, hasSpending, spendingRows } from './spendingChart';

/** 목업 보드 6의 2026년: 3월, 6월, 9월, 10월, 11월에 구매가 있다. */
const MOCKUP = [0, 0, 189000, 0, 0, 248000, 0, 0, 399000, 259000, 744000, 0];
const NONE = new Array<number>(12).fill(0);

describe('hasSpending', () => {
  it('구매금액이 있는 달이 하나라도 있으면 그릴 것이 있다', () => {
    expect(hasSpending(MOCKUP)).toBe(true);
    expect(hasSpending([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1])).toBe(true);
  });

  it('0원으로 적은 구매뿐인 해는 그릴 것이 없다', () => {
    expect(hasSpending(NONE)).toBe(false);
    expect(hasSpending([])).toBe(false);
  });
});

describe('buildSpendingChart', () => {
  it('목업의 치수대로 열두 달의 칸을 나눈다', () => {
    const chart = buildSpendingChart(MOCKUP, 960);

    expect(chart).toMatchObject({ width: 960, height: 320, baselineY: 268.5, monthLabelY: 296 });
    expect(chart.months.map((month) => month.month)).toEqual([
      1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12,
    ]);
    expect(chart.months.map((month) => month.centerX)).toEqual([
      40, 120, 200, 280, 360, 440, 520, 600, 680, 760, 840, 920,
    ]);
  });

  it('가장 많이 쓴 달의 막대가 가장 높고 나머지는 금액에 비례한다', () => {
    const chart = buildSpendingChart(MOCKUP, 960);
    const bars = chart.months.filter((month) => month.bar !== null);

    expect(bars.map((month) => [month.month, month.bar])).toEqual([
      [3, { x: 178, y: 207, width: 44, height: 61 }],
      [6, { x: 418, y: 188, width: 44, height: 80 }],
      [9, { x: 658, y: 139.3, width: 44, height: 128.7 }],
      [10, { x: 738, y: 184.5, width: 44, height: 83.5 }],
      [11, { x: 818, y: 28, width: 44, height: 240 }],
    ]);
  });

  it('금액은 막대 위에 적는다', () => {
    const chart = buildSpendingChart(MOCKUP, 960);

    expect(chart.months.map((month) => month.amountY)).toEqual([
      null,
      null,
      197,
      null,
      null,
      178,
      null,
      null,
      129.3,
      174.5,
      18,
      null,
    ]);
  });

  it('구매가 없는 달은 막대도 금액도 없다', () => {
    const january = buildSpendingChart(MOCKUP, 960).months[0];

    expect(january).toEqual({
      month: 1,
      amount: 0,
      centerX: 40,
      bar: null,
      amountY: null,
      largest: false,
    });
  });

  it('가장 많이 쓴 달만 표시한다', () => {
    const chart = buildSpendingChart(MOCKUP, 960);

    expect(chart.months.filter((month) => month.largest).map((month) => month.month)).toEqual([11]);
  });

  it('가장 많이 쓴 달이 여럿이면 모두 표시한다', () => {
    const months = [0, 500000, 0, 0, 120000, 0, 0, 500000, 0, 0, 0, 500000];
    const chart = buildSpendingChart(months, 960);

    expect(chart.months.filter((month) => month.largest).map((month) => month.month)).toEqual([
      2, 8, 12,
    ]);
    expect(chart.months[1]?.bar?.height).toBe(240);
    expect(chart.months[11]?.bar?.height).toBe(240);
  });

  it('한 달에만 구매가 있으면 그 달이 가장 높은 막대다', () => {
    const months = [...NONE];
    months[11] = 345000;
    const december = buildSpendingChart(months, 960).months[11];

    expect(december?.bar).toEqual({ x: 898, y: 28, width: 44, height: 240 });
    expect(december?.largest).toBe(true);
  });

  it('금액이 아주 작은 달도 막대가 보인다', () => {
    const months = [1000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2000000];
    const january = buildSpendingChart(months, 960).months[0];

    expect(january?.bar?.height).toBe(2);
    expect(january?.bar?.y).toBe(266);
    expect(january?.amountY).toBe(256);
  });

  it('구매가 하나도 없으면 막대가 없다', () => {
    const chart = buildSpendingChart(NONE, 960);

    expect(chart.months).toHaveLength(12);
    expect(chart.months.every((month) => month.bar === null && !month.largest)).toBe(true);
  });

  it('자리의 너비에 맞춰 칸을 나눈다', () => {
    const chart = buildSpendingChart(MOCKUP, 720);

    expect(chart.width).toBe(720);
    expect(chart.months.map((month) => month.centerX)).toEqual([
      30, 90, 150, 210, 270, 330, 390, 450, 510, 570, 630, 690,
    ]);
    expect(chart.months[10]?.bar).toEqual({ x: 608, y: 28, width: 44, height: 240 });
  });

  it('칸이 좁으면 옆 막대와 떨어지게 막대를 4px 단위로 줄인다', () => {
    // 화면 너비 640px과 600px일 때의 본문 너비.
    expect(buildSpendingChart(MOCKUP, 576).months[10]?.bar?.width).toBe(36);
    expect(buildSpendingChart(MOCKUP, 536).months[10]?.bar?.width).toBe(32);

    const chart = buildSpendingChart(MOCKUP, 536);
    const october = chart.months[9]?.bar;
    const november = chart.months[10]?.bar;
    const octoberRight = (october?.x ?? 0) + (october?.width ?? 0);
    expect((november?.x ?? 0) - octoberRight).toBeGreaterThanOrEqual(12);
  });

  it('맨 끝 달의 막대와 글자가 그림 밖으로 나가지 않는다', () => {
    for (const width of [536, 720, 960]) {
      const chart = buildSpendingChart(new Array<number>(12).fill(100000), width);
      const first = chart.months[0];
      const last = chart.months[11];

      expect(first?.bar?.x).toBeGreaterThanOrEqual(0);
      expect((last?.bar?.x ?? 0) + (last?.bar?.width ?? 0)).toBeLessThanOrEqual(width);
      // 달 이름은 가로선 아래, 그림 안에 있다.
      expect(chart.monthLabelY).toBeGreaterThan(chart.baselineY);
      expect(chart.monthLabelY).toBeLessThan(chart.height);
      // 금액은 어느 달이든 그림 안에 있다.
      for (const month of chart.months) {
        expect(month.amountY).toBeGreaterThanOrEqual(14);
      }
    }
  });

  it('넓은 자리에서는 이웃한 달의 금액이 같아도 올리지 않는다', () => {
    const months = [0, 0, 150000, 150000, 0, 0, 0, 0, 0, 0, 0, 600000];
    const chart = buildSpendingChart(months, 960);

    // 60 / 240 높이의 막대. 금액은 둘 다 그 10px 위다.
    expect(chart.months[2]?.amountY).toBe(198);
    expect(chart.months[3]?.amountY).toBe(198);
    expect(chart.height).toBe(320);
  });

  it('칸이 금액보다 좁으면 이웃한 달의 비슷한 금액을 한 줄 위로 올린다', () => {
    const months = [0, 0, 150000, 150000, 150000, 0, 0, 0, 0, 0, 0, 600000];
    const chart = buildSpendingChart(months, 536);

    // 3월은 제자리, 4월은 한 줄 위, 5월은 4월과 높이가 달라져 다시 제자리다.
    expect(chart.months[2]?.amountY).toBe(198);
    expect(chart.months[3]?.amountY).toBe(182);
    expect(chart.months[4]?.amountY).toBe(198);
    // 막대는 그대로다.
    expect(chart.months[3]?.bar?.y).toBe(208);
  });

  it('높이가 한 줄 넘게 다른 금액은 칸이 좁아도 그대로 둔다', () => {
    const chart = buildSpendingChart(MOCKUP, 536);

    // 9월 399,000, 10월 259,000, 11월 744,000은 이웃이지만 높이가 서로 멀다.
    expect(chart.months.map((month) => month.amountY)).toEqual(
      buildSpendingChart(MOCKUP, 960).months.map((month) => month.amountY),
    );
  });

  it('구매가 없는 달을 사이에 둔 금액은 올리지 않는다', () => {
    const months = [0, 0, 150000, 0, 150000, 0, 0, 0, 0, 0, 0, 600000];
    const chart = buildSpendingChart(months, 536);

    expect(chart.months[2]?.amountY).toBe(198);
    expect(chart.months[4]?.amountY).toBe(198);
  });

  it('넓은 자리에서는 옆 달의 막대가 더 높아도 금액을 올리지 않는다', () => {
    const months = [0, 0, 0, 0, 0, 0, 0, 0, 0, 1000000, 2000000, 0];
    const chart = buildSpendingChart(months, 960);

    expect(chart.months[9]?.amountY).toBe(138);
    expect(chart.months[10]?.amountY).toBe(18);
    expect(chart.height).toBe(320);
  });

  it('칸이 좁아 금액이 옆 달의 더 높은 막대에 걸치면 그 막대 위로 올린다', () => {
    // 10월의 `1,000,000`이 11월의 막대에 걸친다. 11월의 막대 위로 올리면 11월의 금액과 같은 줄이라
    // 11월의 금액이 다시 한 줄 올라가고, 위로 넘친 12px만큼 전체가 내려간다.
    const months = [0, 0, 0, 0, 0, 0, 0, 0, 0, 1000000, 2000000, 0];
    const chart = buildSpendingChart(months, 536);

    expect(chart.height).toBe(332);
    expect(chart.months[9]?.bar).toMatchObject({ y: 160, height: 120 });
    expect(chart.months[10]?.bar).toMatchObject({ y: 40, height: 240 });
    expect(chart.months[9]?.amountY).toBe(30);
    expect(chart.months[10]?.amountY).toBe(14);
  });

  it('앞 달의 막대가 더 높을 때도 그 막대 위로 올린다', () => {
    const months = [0, 0, 0, 0, 0, 0, 0, 0, 0, 2000000, 1000000, 0];
    const chart = buildSpendingChart(months, 536);

    // 10월의 금액은 제자리(막대 위 10px), 11월의 금액은 10월의 막대 위로 가서 한 줄 더 올라간다.
    // 위로 넘친 12px만큼 전체가 내려간다.
    expect(chart.height).toBe(332);
    expect(chart.months[9]?.bar?.y).toBe(40);
    expect(chart.months[9]?.amountY).toBe(30);
    expect(chart.months[10]?.amountY).toBe(14);
  });

  it('옆 달의 막대가 금액보다 낮으면 걸쳐도 그대로 둔다', () => {
    const months = [0, 0, 0, 0, 0, 0, 0, 0, 0, 2000000, 300000, 0];
    const chart = buildSpendingChart(months, 536);

    // 10월의 `2,000,000`은 11월의 낮은 막대 위를 지나간다.
    expect(chart.months[9]?.amountY).toBe(18);
    expect(chart.height).toBe(320);
  });

  it('올린 금액이 위로 넘치면 그만큼 전체를 내리고 그림을 키운다', () => {
    // 가장 많이 쓴 달이 이웃해 있다. 둘째 금액을 올리면 글자 밑선이 2가 되어 잘린다.
    const months = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500000, 500000];
    const chart = buildSpendingChart(months, 536);

    expect(chart.height).toBe(332);
    expect(chart.baselineY).toBe(280.5);
    expect(chart.monthLabelY).toBe(308);
    expect(chart.months[10]?.bar).toMatchObject({ y: 40, height: 240 });
    expect(chart.months[10]?.amountY).toBe(30);
    expect(chart.months[11]?.amountY).toBe(14);
  });
});

describe('spendingRows', () => {
  it('구매가 있는 달만 최근 달부터 한 줄씩 만든다', () => {
    expect(spendingRows(MOCKUP)).toEqual([
      { month: 11, amount: 744000, share: 100, largest: true },
      { month: 10, amount: 259000, share: 34.8, largest: false },
      { month: 9, amount: 399000, share: 53.6, largest: false },
      { month: 6, amount: 248000, share: 33.3, largest: false },
      { month: 3, amount: 189000, share: 25.4, largest: false },
    ]);
  });

  it('가장 많이 쓴 달이 여럿이면 모두 표시한다', () => {
    const months = [0, 500000, 0, 0, 120000, 0, 0, 500000, 0, 0, 0, 0];

    expect(spendingRows(months)).toEqual([
      { month: 8, amount: 500000, share: 100, largest: true },
      { month: 5, amount: 120000, share: 24, largest: false },
      { month: 2, amount: 500000, share: 100, largest: true },
    ]);
  });

  it('금액이 아주 작은 달도 막대가 보이게 길이를 남긴다', () => {
    const rows = spendingRows([1000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2000000]);

    expect(rows.map((row) => row.share)).toEqual([100, 4]);
  });

  it('구매가 하나도 없으면 줄이 없다', () => {
    expect(spendingRows(NONE)).toEqual([]);
  });
});
