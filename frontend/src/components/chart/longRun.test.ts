import { describe, expect, it } from "vitest";
import type { LongRun } from "../../types";
import { openLabelBox, openRunLabel, raiseAbove, runWidth } from "./longRun";

const days = (count: number) => Array.from({ length: count }, (_, i) => `2026-11-${String(i + 1).padStart(2, "0")}`);
const candles = (closes: number[]) => days(closes.length).map((date, i) => ({ date, close: closes[i] }));
const run = (more: Partial<LongRun> = {}): LongRun => ({ start: "2026-11-01", sells: [], end: "2026-11-06", status: "open", ...more });

describe("진행 중 글자", () => {
  it("시작한 날이 1일째이고, %는 시작한 날 종가에서 마지막 종가까지다", () => {
    expect(openRunLabel(run({ sells: ["2026-11-03"] }), candles([1000, 990, 980, 990, 1000, 1021]))).toBe("롱 진행 중 · 6일째 · +2.1% · 남은 2/3");
    expect(openRunLabel(run({ end: "2026-11-01" }), candles([1000]))).toBe("롱 진행 중 · 1일째 · 0.0% · 남은 3/3");
    expect(openRunLabel(run({ start: "2026-11-02", sells: ["2026-11-03", "2026-11-04"] }), candles([1, 1000, 1, 965])))
      .toBe("롱 진행 중 · 3일째 · -3.5% · 남은 1/3");
    expect(openRunLabel(run(), candles([1000, 999.9]))).toContain(" 0.0% ");   // "-0.0%"가 아니다
  });

  it("끝난 것에는 없다", () => {
    expect(openRunLabel(run({ status: "done" }), candles([1000, 1100]))).toBeUndefined();
    expect(openRunLabel(run({ status: "stopped" }), candles([1000, 900]))).toBeUndefined();
  });
});

it("선 굵기: 파는 날까지는 앞 굵기이고 그다음부터 얇아진다", () => {
  const sold = run({ sells: ["2026-11-02", "2026-11-04"] });
  expect(days(5).map((day) => runWidth(sold, day))).toEqual([4, 2.5, 2.5, 1.5, 1.5]);   // 그 캔들에서 다음 캔들로 가는 굵기
});

it("숫자가 겹치면 뒤 숫자를 위로 올린다", () => {
  const box = (x: number, y: number) => ({ x, y, width: 6, height: 12 });
  expect(raiseAbove(box(5, 100), [])).toEqual(box(5, 100));
  expect(raiseAbove(box(5, 100), [box(0, 105)])).toEqual(box(5, 93));
  expect(raiseAbove(box(5, 100), [box(0, 105), box(9, 90)])).toEqual(box(5, 78));   // 올린 자리가 또 겹치면 더 위로
  expect(raiseAbove(box(5, 100), [box(20, 100)])).toEqual(box(5, 100));
});

describe("진행 중 글자의 자리", () => {
  const size = { width: 100, height: 20 }, chart = { width: 400, height: 300 };
  it("마지막 캔들 오른쪽", () => {
    expect(openLabelBox({ x: 200, y: 150 }, size, [], chart)).toEqual({ ...size, x: 208, y: 140 });
  });
  it("오른쪽에 자리가 없으면 안쪽으로 옮기고 캔들 위로 비킨다. 위가 막히면 아래로", () => {
    const bars = [{ x: 100, high: 10, low: 20 }, { x: 320, high: 120, low: 170 }, { x: 380, high: 140, low: 160 }];
    expect(openLabelBox({ x: 380, y: 150 }, size, bars, chart)).toEqual({ ...size, x: 296, y: 92 });
    expect(openLabelBox({ x: 380, y: 150 }, size, [{ x: 320, high: 70, low: 170 }], chart)).toEqual({ ...size, x: 296, y: 178 });
  });
  it("차트보다 넓어도 왼쪽 끝을 지킨다", () => {
    expect(openLabelBox({ x: 40, y: 150 }, size, [], { width: 90, height: 300 }).x).toBe(4);
  });
});
