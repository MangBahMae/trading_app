import { describe, expect, it, vi } from "vitest";
import type { DoublePatternLine } from "../../types";
import { DoublePatternPrimitive, keepLargerLabels, labelText, type PatternLabel } from "./DoublePatternPrimitive";
import type { TimeAxis } from "./timeAxis";

const line = (patch: Partial<DoublePatternLine> = {}): DoublePatternLine => ({
  side: "long", status: "completed", small: false, height: 20, neckline: 120,
  points: [["10", 120], ["20", 100], ["30", 120], ["40", 102], ["50", 120]]
    .map(([day, price]) => ({ date: `2026-01-${day}`, price: Number(price) })),
  ...patch,
});

function setup(lines: DoublePatternLine[]) {
  const ctx = {
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), arc: vi.fn(), fill: vi.fn(),
    stroke: vi.fn(), setLineDash: vi.fn(), measureText: () => ({ width: 40 }), strokeText: vi.fn(), fillText: vi.fn(),
  };
  const primitive = new DoublePatternPrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 200 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<DoublePatternPrimitive["attached"]>[0]);
  primitive.setData(lines, { dateToX: (d: string) => Number(d.slice(-2)) * 10 } as unknown as TimeAxis);
  primitive.paneViews()[0].renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 450, height: 300 } }),
  } as unknown as Parameters<NonNullable<ReturnType<ReturnType<DoublePatternPrimitive["paneViews"]>[number]["renderer"]>>["draw"]>[0]);
  return ctx;
}

describe("더블 패턴 선", () => {
  it("다섯 점을 잇고, 두 저점에 점을 찍고, 가운데 고점 위에 이름을 쓴다", () => {
    const ctx = setup([line()]);
    expect(ctx.moveTo.mock.calls).toEqual([[100, 80], [100, 80]]);                                   // 완성선, W
    expect(ctx.lineTo.mock.calls).toEqual([[500, 80], [200, 100], [300, 80], [400, 98], [500, 80]]);
    expect(ctx.arc.mock.calls.map(([x, y]) => [x, y])).toEqual([[200, 100], [400, 98]]);
    expect(ctx.setLineDash.mock.calls).toEqual([[[3, 3]], [[]], [[]]]);                               // 완성선만 점선
    expect(ctx.fillText).toHaveBeenCalledWith("더블바텀", 280, 66);
  });

  it("만드는 중은 점선이고, 작은 패턴은 글자가 없다", () => {
    const forming = setup([line({ side: "short", status: "forming" })]);
    expect(forming.setLineDash).toHaveBeenCalledWith([6, 4]);
    expect(forming.fillText).toHaveBeenCalledWith("만드는 중", 280, 94);     // 더블탑은 가운데 저점 아래
    expect(setup([line({ small: true })]).fillText).not.toHaveBeenCalled();
  });

  it("줄 것이 없으면 그리지 않는다", () => {
    expect(setup([]).stroke).not.toHaveBeenCalled();
  });

  it("이름", () => {
    expect([line(), line({ side: "short" }), line({ status: "forming" })].map(labelText)).toEqual(["더블바텀", "더블탑", "만드는 중"]);
  });

  it("글자가 겹치면 큰 패턴의 글자만 남긴다", () => {
    const label = (text: string, x: number, y: number, size: number): PatternLabel => ({ text, x, y, size, width: 40, color: "" });
    const kept = keepLargerLabels([label("작은 것", 20, 5, 1), label("큰 것", 0, 0, 9), label("옆", 40, 0, 1), label("아래", 0, 16, 1)]);
    expect(kept.map((l) => l.text)).toEqual(["큰 것", "옆", "아래"]);
  });
});
