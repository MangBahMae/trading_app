import { describe, expect, it, vi } from "vitest";
import { THEME } from "./chartTheme";
import { createTimeAxis, makeBarIndex } from "./timeAxis";
import { ZonePrimitive, type ZoneSpec } from "./ZonePrimitive";

const index = makeBarIndex(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]);
const axis = createTimeAxis(index, { logicalToCoordinate: (l) => l * 10, coordinateToLogical: (x) => x / 10 });
const base: ZoneSpec = { time1: "2026-01-02", time2: "2026-01-04", top: 200, bottom: 180, selected: false };

function draw(spec: Partial<ZoneSpec>) {
  const context = {
    globalAlpha: 1, fillStyle: "", strokeStyle: "", lineWidth: 0,
    setLineDash: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(),
  };
  const zone = new ZonePrimitive({ ...base, ...spec }, { axis, lastClose: 100 });
  zone.attached({
    chart: {}, series: { priceToCoordinate: (p: number) => 300 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<ZonePrimitive["attached"]>[0]);
  let border: [string, number] | null = null;
  context.strokeRect.mockImplementationOnce(() => { border = [context.strokeStyle, context.lineWidth]; });
  const view = zone.paneViews()[0];
  view.renderer()!.draw({ useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context }) } as never);
  return {
    alpha: context.globalAlpha, dash: context.setLineDash.mock.calls.length, border,
    rects: context.fillRect.mock.calls, zOrder: view.zOrder!(),
  };
}

describe("존 그리기", () => {
  const color = THEME.zone.above.border;
  it("그린 존: 진한 실선, 고르면 꼭지점 네 개", () => {
    expect(draw({})).toEqual({ alpha: 1, dash: 0, border: [color, 1], rects: [[10, 100, 20, 20]], zOrder: "bottom" });
    expect(draw({ selected: true })).toMatchObject({ alpha: 1, dash: 0, border: [color, 3], rects: { length: 5 } });
  });

  it("제안 존: 같은 색을 더 옅게, 점선", () => {
    expect(draw({ suggested: true })).toEqual({ alpha: 1, dash: 1, border: [THEME.zone.above.suggestedBorder, 1], rects: [[10, 100, 20, 20]], zOrder: "bottom" });
  });

  it("고른 제안 존: 굵은 실선, 꼭지점 없음", () => {
    expect(draw({ suggested: true, selected: true })).toMatchObject({ dash: 0, border: [color, 3], rects: { length: 1 } });
  });
});
