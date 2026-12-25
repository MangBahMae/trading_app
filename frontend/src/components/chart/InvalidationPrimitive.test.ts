import { describe, expect, it, vi } from "vitest";
import type { InvalidationLine } from "../../types";
import { THEME } from "./chartTheme";
import { InvalidationPrimitive } from "./InvalidationPrimitive";
import { createTimeAxis, makeBarIndex } from "./timeAxis";

const DAYS = Array.from({ length: 10 }, (_, i) => `2026-11-${String(i + 11).padStart(2, "0")}`);   // 11/11 ~ 11/20
const line = (price: number, end: string, broken: boolean): InvalidationLine => ({ price, end, broken });

// 반환: 그은 선마다 [점선인지, 지나간 점들]
function draw(date: string | null, lines: InvalidationLine[]) {
  const strokes: { dash: number[]; points: number[][]; color: string }[] = [];
  let dash: number[] = [], points: number[][] = [];
  const ctx = {
    strokeStyle: "", lineWidth: 0, save: vi.fn(), restore: vi.fn(), fillText: vi.fn(), strokeText: vi.fn(),
    setLineDash: (value: number[]) => { dash = value; },
    beginPath: () => { points = []; },
    moveTo: (x: number, y: number) => { points.push([x, y]); },
    lineTo: (x: number, y: number) => { points.push([x, y]); },
    stroke: () => { strokes.push({ dash, points, color: ctx.strokeStyle }); },
  };
  const primitive = new InvalidationPrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 200 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<InvalidationPrimitive["attached"]>[0]);
  // 한 칸 = 10px
  const axis = createTimeAxis(makeBarIndex(DAYS), { logicalToCoordinate: (l) => l * 10, coordinateToLogical: (x) => x / 10 });
  primitive.setData(date, lines, axis);
  const [view] = primitive.paneViews();
  view.renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 450, height: 300 } }),
  } as unknown as Parameters<NonNullable<ReturnType<typeof view["renderer"]>>["draw"]>[0]);
  expect(ctx.fillText).not.toHaveBeenCalled();
  expect(ctx.strokeText).not.toHaveBeenCalled();
  return strokes;
}

describe("무효선", () => {
  it("신호 캔들부터 무효된 날까지 노란 점선을 긋고 그 끝에 ✕를 찍는다", () => {
    expect(draw("2026-11-15", [line(80, "2026-11-19", true)])).toEqual([
      { dash: [4, 3], points: [[40, 120], [80, 120]], color: THEME.invalidation },
      { dash: [], points: [[75, 115], [85, 125], [75, 125], [85, 115]], color: THEME.invalidation },
    ]);
  });

  it("안 깨졌으면 ✕ 없이 받은 날까지 긋는다. 가격이 다르면 선이 따로다", () => {
    expect(draw("2026-11-15", [line(80, "2026-11-20", false), line(70, "2026-11-20", false)]).map((s) => s.points))
      .toEqual([[[40, 120], [90, 120]], [[40, 130], [90, 130]]]);
  });

  it.each([
    ["마지막 캔들에 난 신호", "2026-11-20", 90, 140],
    ["뒤에 캔들이 4개", "2026-11-16", 50, 100],
    ["뒤에 캔들이 5개 - 그대로", "2026-11-15", 40, 90],
    ["뒤에 캔들이 9개 - 그대로", "2026-11-11", 0, 90],
  ])("안 깨진 선은 오른쪽 빈 공간까지 늘려 최소 5칸이다: %s", (_, date, start, end) => {
    expect(draw(date, [line(80, "2026-11-20", false)]).map((s) => s.points)).toEqual([[[start, 120], [end, 120]]]);
  });

  it("깨진 선은 짧아도 늘리지 않고 ✕에서 끝낸다. 같은 날 안 깨진 선만 늘린다", () => {
    expect(draw("2026-11-19", [line(80, "2026-11-20", true), line(70, "2026-11-20", false)]).map((s) => s.points)).toEqual([
      [[80, 120], [90, 120]], [[85, 115], [95, 125], [85, 125], [95, 115]],
      [[80, 130], [130, 130]],
    ]);
  });

  it("무효선이 없는 날과 날짜를 안 고른 때는 긋지 않는다", () => {
    expect(draw("2026-11-15", [])).toEqual([]);
    expect(draw(null, [line(80, "2026-11-19", true)])).toEqual([]);
  });
});
