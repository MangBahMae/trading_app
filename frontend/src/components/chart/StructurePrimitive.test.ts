import { describe, expect, it, vi } from "vitest";
import type { ISeriesPrimitivePaneRenderer, SeriesAttachedParameter, Time } from "lightweight-charts";
import { StructurePrimitive, structureStyle } from "./StructurePrimitive";
import { currentStructure, type StructureOverlay } from "./structureOverlay";

const point = (day: number, price: number) => ({ date: `2026-01-${String(day).padStart(2, "0")}`, price });
const candidate: StructureOverlay = {
  event_id: "unified-1", source_event_id: "source-1", structure_id: "formation-1",
  pattern: "double_bottom", direction: "long", active: true, representative: true,
  stage: "candidate", occurred_on: "2026-01-07",
  body: [point(1, 90), point(3, 100), point(4, 91)], neckline: point(3, 100),
  confirmed: point(6, 105), retest: point(7, 100),
};
const snapshot = { asOf: "2026-01-08", item: candidate };

function canvas() {
  return {
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), closePath: vi.fn(), stroke: vi.fn(), fill: vi.fn(),
    moveTo: vi.fn(), lineTo: vi.fn(), arc: vi.fn(), setLineDash: vi.fn(),
  };
}
function draw(primitive: StructurePrimitive, context: ReturnType<typeof canvas>) {
  const renderer = primitive.paneViews()[0].renderer()!;
  renderer.draw({
    useMediaCoordinateSpace(callback: (scope: { context: typeof context }) => void) { callback({ context }); },
  } as unknown as Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0]);
}

describe("차트 구조 오버레이", () => {
  it("관찰은 점선, 구조 확인은 실선, 후보는 굵은 실선, 종료 상태는 약한 선", () => {
    const watch = structureStyle({ ...candidate, stage: "watch" });
    const confirmed = structureStyle({ ...candidate, stage: "structure" });
    expect(watch.dash.length).toBeGreaterThan(0);
    expect(confirmed.dash).toEqual([]);
    expect(confirmed.width).toBeGreaterThan(watch.width);
    expect(structureStyle(candidate).width).toBeGreaterThan(confirmed.width);
    for (const stage of ["invalidated", "expired"] as const) {
      expect(structureStyle({ ...candidate, stage, active: false }).alpha).toBeLessThan(watch.alpha);
    }
  });

  it("선택일·시간봉이 일치하는 응답만 표시", () => {
    expect(currentStructure(snapshot, snapshot.asOf, 1)).toBe(snapshot);
    expect(currentStructure(snapshot, "2026-01-07", 1)).toBeNull();
    expect(currentStructure(snapshot, snapshot.asOf, 7)).toBeNull();
    expect(currentStructure(undefined, null, 1)).toBeNull();
  });

  it("넥라인의 출발/끝, 본체 피벗, 확인 종가와 별도 재시험을 현재 축으로 투영", () => {
    let zoom = 10;
    const attachment = {
      chart: { timeScale: () => ({ timeToCoordinate: (date: string) => Number(date.slice(-2)) * zoom }) },
      series: { priceToCoordinate: (price: number) => 200 - price },
      requestUpdate: vi.fn(),
    } as unknown as SeriesAttachedParameter<Time>;
    const primitive = new StructurePrimitive(snapshot, true, point(1, 0).date);
    primitive.attached(attachment);
    const ctx = canvas();
    draw(primitive, ctx);
    expect(ctx.moveTo.mock.calls).toEqual([[30, 100], [10, 110], [70, 95]]);
    expect(ctx.lineTo.mock.calls).toEqual([[80, 100], [30, 100], [40, 109], [75, 100], [70, 105], [65, 100]]);
    expect(ctx.arc.mock.calls.at(-1)).toEqual([60, 95, 3.2, 0, Math.PI * 2]);
    zoom = 5;
    const next = canvas();
    draw(primitive, next);
    expect(next.moveTo).toHaveBeenCalledWith(15, 100);
    primitive.detached();
    const after = canvas();
    draw(primitive, after);
    expect(after.stroke).not.toHaveBeenCalled();
  });

  it("둥근 구조는 원본 순서의 다점 선분만 그리고 꺼진 넥라인·선택일 이후 좌표는 생략", () => {
    const item: StructureOverlay = {
      ...candidate, pattern: "rounded_top", direction: "short", stage: "watch",
      body: [point(1, 90), point(2, 95), point(3, 98), point(4, 97), point(5, 93)],
      confirmed: null, retest: null,
    };
    const primitive = new StructurePrimitive({ item, asOf: point(4, 0).date }, false, point(1, 0).date);
    const timeToCoordinate = vi.fn((date: string) => Number(date.slice(-2)));
    primitive.attached({
      chart: { timeScale: () => ({ timeToCoordinate }) },
      series: { priceToCoordinate: (price: number) => price },
      requestUpdate: vi.fn(),
    } as unknown as SeriesAttachedParameter<Time>);
    const ctx = canvas();
    draw(primitive, ctx);
    expect(ctx.moveTo.mock.calls).toEqual([[1, 90]]);
    expect(ctx.lineTo.mock.calls).toEqual([[2, 95], [3, 98], [4, 97]]);
    expect(timeToCoordinate).not.toHaveBeenCalledWith(point(5, 0).date);
    expect(ctx.stroke).toHaveBeenCalledTimes(1);
    expect(ctx.arc).not.toHaveBeenCalled();
  });

  it("확대·날짜 이동 없이 넥라인 교체와 구조 숨김만 해도 캔버스를 다시 그린다", () => {
    const requestUpdate = vi.fn();
    const series = { requestUpdate } as unknown as SeriesAttachedParameter<Time>;
    const withNeckline = new StructurePrimitive(snapshot, true, candidate.body[0].date);
    withNeckline.attached(series);
    expect(requestUpdate).toHaveBeenCalledTimes(1);
    withNeckline.detached();
    const bodyOnly = new StructurePrimitive(snapshot, false, candidate.body[0].date);
    bodyOnly.attached(series);
    expect(requestUpdate).toHaveBeenCalledTimes(3);
    bodyOnly.detached();
    expect(requestUpdate).toHaveBeenCalledTimes(4);
  });
});
