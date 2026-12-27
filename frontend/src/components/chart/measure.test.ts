import { beforeEach, describe, expect, it } from "vitest";
import { createMeasureTool, measureLabelPosition, measureStats, measureTexts, type MeasurePoint, type MeasureRange } from "./measure";
import { addDays, createTimeAxis, makeBarIndex } from "./timeAxis";

function candles(first: string, count: number, step: number) {
  return Array.from({ length: count }, (_, i) => ({ time: addDays(first, i * step)!, volume: 1000 + i }));
}
const daily = candles("2026-01-01", 100, 1);     // ~ 2026-04-10
const weekly = candles("2026-08-03", 21, 7);     // ~ 2026-12-21
const at = (time: string, price: number): MeasurePoint => ({ time, price });

function measure(bars: typeof daily, step: number, start: MeasurePoint, end: MeasurePoint) {
  const stats = measureStats({ start, end }, makeBarIndex(bars.map((b) => b.time), step), bars);
  return stats && { ...stats, texts: measureTexts(stats) };
}

describe("등락률 계산", () => {
  const low = at("2026-02-06", 60000), high = at("2026-03-17", 75000);
  const between = daily.filter((b) => b.time >= "2026-02-06" && b.time <= "2026-03-17");
  const volume = between.reduce((sum, b) => sum + b.volume, 0);

  it("일봉: 두 날을 포함한 40개 캔들의 거래량을 더한다", () => {
    expect(between).toHaveLength(40);
    expect(measure(daily, 1, low, high)).toMatchObject({ volume, texts: ["+15,000.00 (+25.00%)", "39봉, 39일", "거래량 42.22K"] });
  });

  it("왼쪽으로 재면 봉 수와 일수가 마이너스다. 거래량은 같다", () => {
    expect(measure(daily, 1, high, low)).toMatchObject({ volume, texts: ["-15,000.00 (-20.00%)", "-39봉, -39일", "거래량 42.22K"] });
  });

  it("주봉", () => {
    expect(measure(weekly, 7, at("2026-10-05", 100), at("2026-12-14", 100))!.texts[1]).toBe("10봉, 70일");
  });

  it("같은 자리", () => {
    expect(measure(daily, 1, low, low)!.texts).toEqual(["0.00 (0.00%)", "0봉, 0일", "거래량 1.04K"]);
  });

  it("마지막 캔들 오른쪽 빈 공간도 재고, 없는 캔들의 거래량은 더하지 않는다", () => {
    expect(measure(daily, 1, at("2026-04-09", 100), at("2026-04-20", 110))).toMatchObject({ bars: 11, days: 11, volume: 1098 + 1099 });
    expect(measure(weekly, 7, at("2026-12-21", 100), at("2027-01-11", 90))).toMatchObject({ bars: 3, days: 21, volume: 1020 });
    expect(measure(daily, 1, at("2026-04-15", 100), at("2026-04-20", 110))!.texts[2]).toBe("거래량 0.00");
  });

  it("가격이 0 이하면 재지 않는다", () => {
    for (const price of [0, -1]) {
      expect(measure(daily, 1, at("2026-02-06", price), high)).toBeNull();
      expect(measure(daily, 1, low, at("2026-03-17", price))).toBeNull();
    }
  });

  it.each([
    [0, "0.00"], [999.99, "999.99"], [999.999, "1.00K"], [14970, "14.97K"], [999999, "1.00M"], [1234567, "1.23M"], [2.5e9, "2.50B"], [5e12, "5000.00B"],
  ])("거래량 %d -> %s", (value, text) => {
    expect(measureTexts({ change: 0, changePct: 0, bars: 0, days: 0, volume: value })[2]).toBe(`거래량 ${text}`);
  });

  it("반올림해서 0이면 부호를 붙이지 않는다", () => {
    const texts = (change: number, changePct: number) => measureTexts({ change, changePct, bars: 0, days: 0, volume: 0 })[0];
    expect(texts(0.004, 0.0001)).toBe("0.00 (0.00%)");
    expect(texts(-0.004, -0.0001)).toBe("0.00 (0.00%)");
    expect(texts(-1.5, -0.001)).toBe("-1.50 (0.00%)");
  });
});

describe("숫자 상자 자리", () => {
  const label = { width: 100, height: 50 }, pane = { width: 500, height: 400 };
  const box = { left: 200, right: 300, top: 150, bottom: 250 };

  it("오르면 네모 위, 내리면 아래의 가운데", () => {
    expect(measureLabelPosition(box, true, label, pane)).toEqual({ x: 200, y: 92 });
    expect(measureLabelPosition(box, false, label, pane)).toEqual({ x: 200, y: 258 });
  });

  it.each([
    ["위(범례 아래까지)", { ...box, top: 20 }, true, { x: 200, y: 58 }],
    ["아래", { ...box, bottom: 390 }, false, { x: 200, y: 346 }],
    ["왼쪽", { ...box, left: 0, right: 20 }, true, { x: 4, y: 92 }],
    ["오른쪽", { ...box, left: 480, right: 500 }, true, { x: 396, y: 92 }],
    ["화면 밖으로 옮겨진 네모", { left: -900, right: -800, top: -90, bottom: -20 }, false, { x: 4, y: 58 }],
  ])("차트 밖으로 나가면 안쪽으로 옮긴다: %s", (_, moved, rising, expected) => {
    expect(measureLabelPosition(moved, rising, label, pane)).toEqual(expected);
  });
});

describe("클릭 상태", () => {
  // 한 칸 = 10px, 가격 = 200 - y
  const axis = createTimeAxis(makeBarIndex(daily.map((b) => b.time)), { logicalToCoordinate: (l) => l * 10, coordinateToLogical: (x) => x / 10 });
  let range: MeasureRange | null, locked: boolean, tool: ReturnType<typeof createMeasureTool>;
  beforeEach(() => {
    range = null;
    locked = false;
    tool = createMeasureTool({
      pointAt: ({ x, y }) => {
        const time = axis.xToDate(x);
        return time !== null && y < 200 ? { time, price: 200 - y } : null;
      },
      onChange: (next) => { range = next; },
      setChartLocked: (next) => { locked = next; },
    }, 5);
  });
  const click = (x: number, y: number, shift = false) => {
    const taken = tool.down({ x, y }, shift);
    tool.up({ x, y });
    return taken;
  };
  const drag = (from: [number, number], to: [number, number], shift = false) => {
    const taken = tool.down({ x: from[0], y: from[1] }, shift);
    tool.move({ x: to[0], y: to[1] });
    const during = locked;
    tool.up({ x: to[0], y: to[1] });
    return { taken, during };
  };
  const state = () => [tool.isActive(), tool.isMeasuring()];
  const start = at("2026-01-02", 100);

  it("시작 -> 따라오기 -> 고정 -> 지우기", () => {
    expect(click(10, 100)).toBe(false);
    expect([range, ...state()]).toEqual([null, false, false]);
    expect(click(10, 100, true)).toBe(true);
    expect([range, ...state()]).toEqual([{ start, end: start }, true, true]);
    tool.move({ x: 50, y: 80 });
    expect(range).toEqual({ start, end: at("2026-01-06", 120) });
    click(61, 70);
    const fixed = { start, end: at("2026-01-07", 130) };
    expect([range, ...state()]).toEqual([fixed, true, false]);
    tool.move({ x: 90, y: 10 });
    expect(range).toEqual(fixed);
    click(90, 10);
    expect([range, ...state()]).toEqual([null, false, false]);
  });

  it("두 번째 클릭은 Shift를 눌러도 된다. 고정 뒤 Shift + 클릭은 새로 시작한다", () => {
    click(10, 100, true);
    click(50, 80, true);
    expect(tool.isMeasuring()).toBe(false);
    click(20, 90, true);
    expect([range, tool.isMeasuring()]).toEqual([{ start: at("2026-01-03", 110), end: at("2026-01-03", 110) }, true]);
  });

  it("Shift로 끌었다 놓으면 그 자리에서 고정되고, 끄는 동안만 차트를 잠근다", () => {
    expect(drag([10, 100], [50, 80], true)).toEqual({ taken: true, during: true });
    expect([range, tool.isMeasuring(), locked]).toEqual([{ start, end: at("2026-01-06", 120) }, false, false]);
  });

  it("그냥 끄는 것은 차트에 넘기고, 재는 중이면 고정하지 않고 고정된 뒤면 지우지 않는다", () => {
    click(10, 100, true);
    expect(drag([50, 80], [90, 60])).toEqual({ taken: false, during: false });
    expect(tool.isMeasuring()).toBe(true);
    click(50, 80);
    expect(drag([50, 80], [90, 60])).toEqual({ taken: false, during: false });
    expect([range, tool.isActive()]).toEqual([{ start, end: at("2026-01-06", 120) }, true]);
  });

  it("첫 캔들 왼쪽과 가격 0 이하인 자리는 무시한다", () => {
    for (const [x, y] of [[-20, 100], [10, 200], [10, 250]]) {
      expect(click(x, y, true)).toBe(true);
      expect([range, tool.isActive()]).toEqual([null, false]);
    }
    click(10, 100, true);
    tool.move({ x: 50, y: 80 });
    click(-20, 80);
    click(50, 300);
    expect([range, tool.isMeasuring()]).toEqual([{ start, end: at("2026-01-06", 120) }, true]);
  });

  it("지우면 누르고 있던 중이어도 차트 잠금이 풀리고, 놓아도 다시 생기지 않는다", () => {
    tool.down({ x: 10, y: 100 }, true);
    tool.move({ x: 50, y: 80 });
    tool.clear();
    expect([range, tool.isActive(), locked]).toEqual([null, false, false]);
    tool.up({ x: 60, y: 80 });
    expect([range, tool.isActive()]).toEqual([null, false]);
  });
});
