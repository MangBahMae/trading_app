import { describe, expect, it } from "vitest";
import type { LongRun } from "../../types";
import { THEME } from "./chartTheme";
import { PastRunPrimitive } from "./PastRunPrimitive";
import { createTimeAxis, makeBarIndex } from "./timeAxis";

const DAYS = Array.from({ length: 10 }, (_, i) => `2026-11-${String(i + 11).padStart(2, "0")}`);
const BARS = DAYS.map((time) => ({ time, open: 100, close: 100, high: 120, low: 80, volume: 1 }));
const run = (more: Partial<LongRun>): LongRun => ({ start: DAYS[1], sells: [], end: DAYS[4], status: "done", ...more });

// 한 칸 = 10px, 차트 높이 300, 띠 가운데 = 0.8 -> y 240
function draw(runs: LongRun[]) {
  const rects: number[][] = [], strokes: { color: string; points: number[][] }[] = [], colors = new Set<string>();
  let points: number[][] = [];
  const ctx = {
    fillStyle: "", strokeStyle: "", lineWidth: 0, setLineDash: () => {},
    fillRect: (...rect: number[]) => { colors.add(ctx.fillStyle); rects.push(rect); },
    beginPath: () => { points = []; },
    moveTo: (x: number, y: number) => { points.push([x, y]); },
    lineTo: (x: number, y: number) => { points.push([x, y]); },
    stroke: () => { strokes.push({ color: ctx.strokeStyle, points }); },
  };
  const primitive = new PastRunPrimitive();
  primitive.setData(runs, BARS, createTimeAxis(makeBarIndex(DAYS), { logicalToCoordinate: (l) => l * 10, coordinateToLogical: (x) => x / 10 }), 0.8);
  primitive.paneViews()[0].renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 450, height: 300 } }),
  } as never);
  return { rects, strokes, colors: [...colors] };
}

describe("지난 롱 진행 기록", () => {
  it("거래량 위 같은 높이에 그리고, 팔 때마다 12 -> 8 -> 4px로 가늘어진다", () => {
    expect(draw([run({ sells: [DAYS[2], DAYS[4], DAYS[6]], end: DAYS[6] })])).toEqual({
      rects: [[10, 234, 10, 12], [20, 236, 20, 8], [40, 238, 20, 4]], strokes: [], colors: [THEME.longRun.line],
    });
  });

  it("손절로 끝난 날에만 검정 ✕를 찍는다", () => {
    expect(draw([run({ status: "stopped" })]).strokes).toEqual([
      { color: "#1b1a17", points: [[35, 235], [45, 245], [35, 245], [45, 235]] },
    ]);
    expect(draw([run({})]).strokes).toEqual([]);
  });

  it("없으면 아무것도 안 그린다", () => {
    expect(draw([])).toEqual({ rects: [], strokes: [], colors: [] });
  });
});
