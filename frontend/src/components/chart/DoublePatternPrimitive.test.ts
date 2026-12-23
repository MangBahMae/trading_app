import { describe, expect, it, vi } from "vitest";
import type { DoublePatternFill } from "../../types";
import type { Bar } from "./chartLogic";
import { DoublePatternPrimitive, fillEdge } from "./DoublePatternPrimitive";

const bar = (time: string, high: number, low: number) => ({ time, open: low, high, low, close: high }) as Bar;
const bars = [bar("2026-01-01", 125, 110), bar("2026-01-02", 115, 100), bar("2026-01-03", 118, 104), bar("2026-01-04", 126, 112)];
const fill = (side: DoublePatternFill["side"], neckline: number): DoublePatternFill =>
  ({ side, neckline, start: "2026-01-01", end: "2026-01-03" });

describe("더블 패턴 색칠", () => {
  it("구간 안 캔들의 고가(탑은 저가)까지 칠하고, 완성선을 넘지 않는다", () => {
    expect(fillEdge(fill("long", 120), bars).map((p) => p.price)).toEqual([120, 115, 118]);
    expect(fillEdge(fill("short", 103), bars).map((p) => p.price)).toEqual([110, 103, 104]);
  });

  it("완성선은 점선이고, 표시 중인 캔들이 2개 미만이면 그리지 않는다", () => {
    const ctx = { save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), closePath: vi.fn(),
      fill: vi.fn(), stroke: vi.fn(), setLineDash: vi.fn() };
    const primitive = new DoublePatternPrimitive();
    primitive.attached({
      chart: { timeScale: () => ({ timeToCoordinate: (d: string) => Number(d.slice(-2)) }) },
      series: { priceToCoordinate: (p: number) => p }, requestUpdate: vi.fn(),
    } as unknown as Parameters<DoublePatternPrimitive["attached"]>[0]);
    const draw = () => primitive.paneViews()[0].renderer()!.draw({
      useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx }),
    } as unknown as Parameters<NonNullable<ReturnType<ReturnType<DoublePatternPrimitive["paneViews"]>[number]["renderer"]>>["draw"]>[0]);
    primitive.setData([fill("long", 120)], bars.slice(2));
    draw();
    expect(ctx.fill).not.toHaveBeenCalled();
    primitive.setData([fill("long", 120)], bars);
    draw();
    expect(ctx.fill).toHaveBeenCalledTimes(1);
    expect(ctx.setLineDash).toHaveBeenCalledWith([4, 3]);
    expect(ctx.stroke).toHaveBeenCalledTimes(1);
  });
});
