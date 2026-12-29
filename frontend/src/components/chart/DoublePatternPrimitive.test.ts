import { describe, expect, it, vi } from "vitest";
import type { DoublePatternLine } from "../../types";
import { DoublePatternPrimitive, PATTERN_STYLE } from "./DoublePatternPrimitive";
import type { TimeAxis } from "./timeAxis";

const line = (patch: Partial<DoublePatternLine> = {}): DoublePatternLine => ({
  side: "long", status: "completed", small: false, height: 20, neckline: 120,
  points: [["10", 120], ["20", 100], ["30", 120], ["40", 102], ["50", 120]]
    .map(([day, price]) => ({ date: `2026-01-${day}`, price: Number(price) })),
  ...patch,
});

function setup(lines: DoublePatternLine[]) {
  const opacity: number[] = [];   // 그린 순서대로: 완성선, 선, 점, 점
  const ctx = {
    globalAlpha: 1, lineWidth: 0,
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), arc: vi.fn(),
    fill: vi.fn(() => { opacity.push(ctx.globalAlpha); }), stroke: vi.fn(() => { opacity.push(ctx.globalAlpha); }), setLineDash: vi.fn(), strokeText: vi.fn(), fillText: vi.fn(),
  };
  const primitive = new DoublePatternPrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 200 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<DoublePatternPrimitive["attached"]>[0]);
  primitive.setData(lines, { dateToX: (d: string) => Number(d.slice(-2)) * 10 } as unknown as TimeAxis);
  primitive.paneViews()[0].renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 450, height: 300 } }),
  } as unknown as Parameters<NonNullable<ReturnType<ReturnType<DoublePatternPrimitive["paneViews"]>[number]["renderer"]>>["draw"]>[0]);
  return { ...ctx, opacity };
}

describe("더블 패턴 선", () => {
  it("다섯 점을 잇고, 두 저점에 점을 찍는다. 글자는 쓰지 않는다", () => {
    const ctx = setup([line()]);
    expect(ctx.moveTo.mock.calls).toEqual([[100, 80], [100, 80]]);                                   // 완성선, W
    expect(ctx.lineTo.mock.calls).toEqual([[500, 80], [200, 100], [300, 80], [400, 98], [500, 80]]);
    expect(ctx.arc.mock.calls.map(([x, y]) => [x, y])).toEqual([[200, 100], [400, 98]]);
    expect(ctx.setLineDash.mock.calls).toEqual([[[3, 3]], [[]]]);                                     // 완성선만 점선
    expect(ctx.fillText).not.toHaveBeenCalled();
    expect(ctx.strokeText).not.toHaveBeenCalled();
  });

  it("완성된 것은 1px에 흐리게, 만드는 중은 1.8px 점선에 진하게", () => {
    expect(PATTERN_STYLE).toEqual({ completed: { width: 1, opacity: 0.25 }, forming: { width: 1.8, opacity: 0.9 } });
    const completed = setup([line()]);
    expect([completed.lineWidth, completed.opacity]).toEqual([1, [0.25, 0.25, 0.25, 0.25]]);
    const forming = setup([line({ side: "short", status: "forming" })]);
    expect([forming.lineWidth, forming.opacity]).toEqual([1.8, [0.9, 0.9, 0.9, 0.9]]);
    expect(forming.setLineDash).toHaveBeenCalledWith([6, 4]);
  });

  it("작은 패턴은 점이 작다", () => {
    const radius = (small: boolean) => setup([line({ small })]).arc.mock.calls.map(([, , r]) => r);
    expect([radius(false), radius(true)]).toEqual([[4, 4], [2, 2]]);
  });

  it("줄 것이 없으면 그리지 않는다", () => {
    expect(setup([]).stroke).not.toHaveBeenCalled();
  });
});
