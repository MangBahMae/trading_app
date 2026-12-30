import { describe, expect, it, vi } from "vitest";
import { THEME } from "./chartTheme";
import type { ChartLongRun } from "./longRun";
import { LongRunPrimitive } from "./LongRunPrimitive";
import { createTimeAxis, makeBarIndex } from "./timeAxis";

const DAYS = Array.from({ length: 10 }, (_, i) => `2026-11-${String(i + 11).padStart(2, "0")}`);   // 11/11 ~ 11/20
// 몸통 가운데 = 100 + i (y = 200 - 가격), 고가 120, 저가 80
const BARS = DAYS.map((time, i) => ({ time, open: 95 + i, close: 105 + i, high: 120, low: 80, volume: 1 }));
const run = (more: Partial<ChartLongRun>): ChartLongRun => ({ start: DAYS[1], sells: [], end: DAYS[4], status: "open", ...more });

function draw(runs: ChartLongRun[], { spacing = 10, bars = BARS } = {}) {
  const strokes: { width: number; color: string; points: number[][]; alpha: number }[] = [];
  const dots: number[][] = [], texts: [string, number, number][] = [];
  let points: number[][] = [];
  const ctx = {
    globalAlpha: 1, strokeStyle: "", fillStyle: "", lineWidth: 0, font: "", save: vi.fn(), restore: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(), fill: vi.fn(),
    beginPath: () => { points = []; },
    moveTo: (x: number, y: number) => { points.push([x, y]); },
    lineTo: (x: number, y: number) => { points.push([x, y]); },
    stroke: () => { strokes.push({ width: ctx.lineWidth, color: ctx.strokeStyle, points, alpha: ctx.globalAlpha }); },
    arc: (x: number, y: number) => { dots.push([x, y]); },
    measureText: (text: string) => ({ width: text.length * 12 }),
    fillText: (text: string, x: number, y: number) => { texts.push([text, x, y]); },
  };
  const primitive = new LongRunPrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 200 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<LongRunPrimitive["attached"]>[0]);
  const axis = createTimeAxis(makeBarIndex(bars.map((bar) => bar.time)), { logicalToCoordinate: (l) => l * spacing, coordinateToLogical: (x) => x / spacing });
  primitive.setData(runs, bars, axis);
  const [view] = primitive.paneViews();
  view.renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 450, height: 300 } }),
  } as unknown as Parameters<NonNullable<ReturnType<typeof view["renderer"]>>["draw"]>[0]);
  return { strokes, dots, texts, hitTest: "hitTest" in primitive };
}

describe("롱 진행선", () => {
  it("몸통 가운데를 잇고, 팔 때마다 얇아진다. 시작한 날에 동그라미, 파는 날 캔들 위에 숫자", () => {
    const { strokes, dots, texts, hitTest } = draw([run({ sells: [DAYS[2], DAYS[4], DAYS[6]], end: DAYS[6] })]);
    const color = THEME.longRun.line, alpha = 1;
    expect(strokes).toEqual([
      { width: 4, color, alpha, points: [[10, 99], [20, 98]] },
      { width: 2.5, color, alpha, points: [[20, 98], [30, 97], [40, 96]] },
      { width: 1.5, color, alpha, points: [[40, 96], [50, 95], [60, 94]] },
    ]);
    expect(dots).toEqual([[10, 99]]);
    expect(texts).toEqual([["1", 20, 71], ["2", 40, 71], ["3", 60, 71]]);
    expect(hitTest).toBe(false);   // 누를 수 없다
  });

  it("이틀 연달아 팔아 겹치면 뒤 숫자를 위로 올린다", () => {
    expect(draw([run({ sells: [DAYS[2], DAYS[3], DAYS[4]] })]).texts).toEqual([["1", 20, 71], ["2", 30, 59], ["3", 40, 71]]);
  });

  it("캔들 간격이 5px보다 좁으면 숫자만 숨긴다", () => {
    const runs = [run({ sells: [DAYS[2]] })];
    expect(draw(runs, { spacing: 5 }).texts).toHaveLength(1);
    const dense = draw(runs, { spacing: 4.9 });
    expect(dense.texts).toEqual([]);
    expect([dense.dots.length, dense.strokes.length]).toEqual([1, 2]);
  });

  it("끝난 것은 0.45로 연하게, 진행 중인 것은 진하게 그린다", () => {
    const past = run({ status: "done" }), open = run({ start: DAYS[5], end: DAYS[9], label: "롱 진행 중" });
    const { strokes, dots, texts } = draw([past, open]);
    expect(strokes.map(({ width, alpha }) => [width, alpha])).toEqual([[4, 0.45], [4, 1]]);
    expect(dots).toHaveLength(2);
    expect(texts.map(([text]) => text)).toEqual(["롱 진행 중"]);
  });

  it("손절로 끝난 날에만 ✕를 찍는다", () => {
    expect(draw([run({ status: "stopped" })]).strokes.at(-1)).toEqual(
      { width: 2, alpha: 0.45, color: THEME.longRun.stop, points: [[35, 91], [45, 101], [35, 101], [45, 91]] });
    expect(draw([run({ status: "done" })]).strokes).toHaveLength(1);
    expect(draw([run({})]).strokes).toHaveLength(1);
  });

  it("마지막 캔들 오른쪽에 글자를 쓴다", () => {
    const { texts, strokes } = draw([run({ start: DAYS[8], end: DAYS[9], label: "롱 진행 중" })]);
    expect(texts).toEqual([["롱 진행 중", 104, 91]]);
    expect(strokes).toHaveLength(1);
  });

  it("글자를 안쪽으로 옮기면 마지막 캔들과 세로선으로 잇는다", () => {
    const { strokes, texts } = draw([run({ start: DAYS[9], end: DAYS[9], label: "글".repeat(35) })]);
    const top = texts[0][2] - 10;
    expect(strokes).toEqual([{ width: 1, alpha: 1, color: THEME.longRun.line, points: [[90, 91], [90, top > 91 ? top : top + 20]] }]);
  });

  it("글자를 안쪽으로 옮길 때 판 날의 숫자도 가리지 않는다", () => {
    const label = "글".repeat(35);   // 420px + 여백 - 오른쪽에 자리가 없다
    const lower = BARS.map((bar) => ({ ...bar, open: 85, close: 95, high: 95 }));
    const [number, text] = draw([run({ start: DAYS[6], sells: [DAYS[8]], end: DAYS[9], label })], { bars: lower }).texts;
    expect(number).toEqual(["1", 80, 96]);               // 위 끝이 y 90
    expect(text[2] + 10).toBe(82);                       // 글자 상자(높이 20)의 아래 끝. 숫자를 안 보면 97이라 겹친다
  });

  it("보이는 기간보다 앞에서 시작한 것은 보이는 부분만, 그때 굵기로 그린다", () => {
    const { strokes, dots } = draw([run({ sells: [DAYS[2]], end: DAYS[5] })], { bars: BARS.slice(4) });
    expect(strokes).toEqual([{ width: 2.5, alpha: 1, color: THEME.longRun.line, points: [[0, 96], [10, 95]] }]);
    expect(dots).toEqual([]);
    expect(draw([run({})], { bars: BARS.slice(6) }).strokes).toEqual([]);
  });

  it("없으면 아무것도 안 그린다", () => {
    expect(draw([])).toMatchObject({ strokes: [], dots: [], texts: [] });
  });
});
