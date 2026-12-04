import { describe, expect, it, vi } from "vitest";
import type { IChartApi, ISeriesPrimitivePaneRenderer, SeriesAttachedParameter, Time } from "lightweight-charts";
import { StructurePrimitive, structureStyle, VOLUME_TOP_WITH_ANNOTATIONS } from "./StructurePrimitive";
import { currentStructure, focusStructure, type StructureOverlay, type StructureSnapshot } from "./structureOverlay";

const point = (day: number, price: number) => ({ date: `2026-01-${String(day).padStart(2, "0")}`, price });
const candidate: StructureOverlay = {
  event_id: "unified-1", source_event_id: "source-1", structure_id: "formation-1",
  pattern: "double_bottom", direction: "long", active: true, representative: true,
  stage: "candidate", occurred_on: "2026-01-07",
  body: [point(2, 90), point(4, 100), point(6, 91)], neckline: point(4, 100),
  confirmed: point(7, 105), retest: point(8, 100),
  annotation_curves: [
    { pivot_date: point(2, 0).date, samples: [point(1, 95), point(2, 90), point(3, 94)] },
    { pivot_date: point(6, 0).date, samples: [point(5, 95), point(6, 91), point(7, 93)] },
  ],
};
const snapshot: StructureSnapshot = { asOf: "2026-01-08", item: candidate };

function canvas() {
  return {
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), closePath: vi.fn(), stroke: vi.fn(), fill: vi.fn(),
    moveTo: vi.fn(), lineTo: vi.fn(), arc: vi.fn(), setLineDash: vi.fn(), clip: vi.fn(), rect: vi.fn(),
    bezierCurveTo: vi.fn(),
  };
}
function draw(primitive: StructurePrimitive) {
  const context = canvas();
  const renderer = primitive.paneViews()[0].renderer()!;
  renderer.draw({
    useMediaCoordinateSpace(callback: (scope: unknown) => void) {
      callback({ context, mediaSize: { width: 800, height: 600 } });
    },
  } as unknown as Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0]);
  return context;
}
const attach = (primitive: StructurePrimitive, scales = { x: 10, y: 200 }) => primitive.attached({
  chart: { timeScale: () => ({ timeToCoordinate: (day: string) => Number(day.slice(-2)) * scales.x }) },
  series: { priceToCoordinate: (price: number) => scales.y - price },
  requestUpdate: vi.fn(),
} as unknown as SeriesAttachedParameter<Time>);

describe("차트 구조 강조 곡선", () => {
  it("구간 확대에서 수동 가격축을 해제하고 선택일 이후 봉은 확대 범위에 포함하지 않는다", () => {
    const bars = Array.from({ length: 12 }, (_, i) => ({ time: point(i + 1, 0).date }));
    const applyOptions = vi.fn(), setVisibleLogicalRange = vi.fn();
    const priceScale = vi.fn(() => ({ applyOptions }));
    const chart = { priceScale, timeScale: () => ({ setVisibleLogicalRange }) } as unknown as IChartApi;

    focusStructure(chart, bars.slice(0, 9), bars[4].time, bars[7].time, bars[8].time);
    expect(priceScale).toHaveBeenCalledWith("right");
    expect(applyOptions).toHaveBeenCalledWith({ autoScale: true });
    expect(setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: 0, to: 8 });

    // 후속 봉을 붙여도 같은 선택일의 확대 범위는 그대로다.
    focusStructure(chart, bars, bars[4].time, bars[7].time, bars[8].time);
    expect(setVisibleLogicalRange.mock.calls[1]).toEqual(setVisibleLogicalRange.mock.calls[0]);
    // 선택일까지 남은 기간이 충분하면 원래의 4봉 여백을 유지한다.
    focusStructure(chart, bars, bars[4].time, bars[5].time, bars[11].time);
    expect(setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: 0, to: 9 });
    // 아직 관측할 수 없는 종료일에는 수동 축도 건드리지 않는다.
    focusStructure(chart, bars, bars[4].time, bars[9].time, bars[8].time);
    expect(priceScale).toHaveBeenCalledTimes(3);
    expect(setVisibleLogicalRange).toHaveBeenCalledTimes(3);
  });

  it("관찰은 점선, 확인은 실선, 후보는 굵은 실선, 종료는 약한 선", () => {
    const watch = structureStyle({ ...candidate, stage: "watch" });
    const confirmed = structureStyle({ ...candidate, stage: "structure" });
    expect(watch.dash.length).toBeGreaterThan(0);
    expect(confirmed.dash.length).toBe(0);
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

  it("각 저점 아래 7px의 별도 곡선과 원본 가격의 넥라인·확인·재시험을 현재 축으로 투영", () => {
    const scales = { x: 10, y: 200 };
    const primitive = new StructurePrimitive(snapshot, true, point(1, 0).date);
    attach(primitive, scales);
    const ctx = draw(primitive);
    expect(ctx.rect).toHaveBeenCalledWith(0, 0, 800, 600 * VOLUME_TOP_WITH_ANNOTATIONS);
    expect(ctx.clip).toHaveBeenCalledOnce();
    expect(ctx.moveTo.mock.calls).toEqual([[40, 100], [10, 112], [50, 112], [80, 95]]);
    expect(ctx.bezierCurveTo.mock.calls.map(args => args.slice(4))).toEqual([
      [20, 117], [30, 113], [60, 116], [70, 114],
    ]);
    // 넥라인과 두 원본 기호에만 직선·원이 남는다.
    expect(ctx.lineTo.mock.calls).toEqual([[80, 100], [85, 100], [80, 105], [75, 100]]);
    expect(ctx.arc.mock.calls).toEqual([[70, 95, 3.2, 0, Math.PI * 2]]);
    scales.x = 5;
    scales.y = 250;
    const next = draw(primitive);
    expect(next.bezierCurveTo.mock.calls[0].slice(4)).toEqual([10, 167]);
    primitive.detached();
    expect(draw(primitive).stroke).not.toHaveBeenCalled();
  });

  it.each(["long", "short"] as const)("둥근 %s 방향은 한 가지 극점만 만들고 모든 봉의 바깥쪽에 위치", (direction) => {
    const sign = direction === "long" ? 1 : -1;
    const values = [101, 96, 98, 93, 94, 97, 96, 99];
    const samples = values.map((v, i) => point(i + 1, 100 + sign * (v - 100)));
    const item: StructureOverlay = { ...candidate, direction, pattern: direction === "long" ? "rounded_bottom" : "rounded_top",
      confirmed: null, retest: null, annotation_curves: [{ pivot_date: samples[3].date, samples }] };
    const primitive = new StructurePrimitive({ ...snapshot, item }, false, samples[0].date);
    attach(primitive);
    const ctx = draw(primitive);
    expect(ctx.moveTo).toHaveBeenCalledTimes(1);
    expect(ctx.lineTo).not.toHaveBeenCalled();
    expect(ctx.bezierCurveTo).toHaveBeenCalledTimes(7);
    const endpoints = ctx.bezierCurveTo.mock.calls.map(args => args.slice(4));
    const knots = [ctx.moveTo.mock.calls[0], ...endpoints];
    expect(knots[3][1]).toBe(200 - samples[3].price + sign * 7);
    for (const [i, [x, y]] of knots.entries()) {
      expect(x).toBe((i + 1) * 10);
      expect(sign * (y - (200 - samples[i].price))).toBeGreaterThanOrEqual(7);
      if (i > 0) expect(sign * (i <= 3 ? 1 : -1) * (y - knots[i-1][1])).toBeGreaterThanOrEqual(-0);
    }
    for (const [i, [c1x,c1y,c2x,c2y]] of ctx.bezierCurveTo.mock.calls.entries()) {
      const [a, b] = [knots[i], knots[i+1]];
      expect(c1x).toBeGreaterThan(a[0]);
      expect(c2x).toBeGreaterThan(c1x);
      expect(c2x).toBeLessThan(b[0]);
      for (const y of [c1y, c2y]) {
        expect(y).toBeGreaterThanOrEqual(Math.min(a[1], b[1]));
        expect(y).toBeLessThanOrEqual(Math.max(a[1], b[1]));
      }
    }
  });

  it("시험일 이후의 봉과 아직 발생하지 않은 시험을 그리지 않고, 옛 응답에는 피벗 연결선을 만들지 않는다", () => {
    const item = { ...candidate, confirmed: null, retest: null };
    const primitive = new StructurePrimitive({ asOf: point(2, 0).date, item }, false, point(1, 0).date);
    attach(primitive);
    expect(draw(primitive).bezierCurveTo.mock.calls.map(args => args.slice(4))).toEqual([[20, 117]]);
    const archived = new StructurePrimitive({ ...snapshot, item: { ...item, annotation_curves: undefined } }, false, point(1, 0).date);
    attach(archived);
    const ctx = draw(archived);
    expect(ctx.stroke).not.toHaveBeenCalled();
  });

  it.each(["long", "short"] as const)("급경사 %s 주석은 큰 캔들 몸통의 양쪽 모서리 밖을 지난다", direction => {
    const bottom = direction === "long";
    const prices = bottom ? [150, 80, 150] : [70, 140, 70];
    const samples = prices.map((price, i) => point(i + 1, price));
    const bars = samples.map(({ date, price }) => ({
      time: date, low: bottom ? price : price - 10, high: bottom ? price + 10 : price,
      open: price, close: bottom ? price + 5 : price - 5, volume: 10,
    }));
    const item = { ...candidate, direction, annotation_curves: [{ pivot_date: samples[1].date, samples }] };
    const primitive = new StructurePrimitive({ ...snapshot, item }, false, samples[0].date, bars);
    attach(primitive);
    const ctx = draw(primitive);
    const bodyEdge = 200 - prices[1];
    expect(ctx.bezierCurveTo.mock.calls.map(args => args.slice(4))).toEqual([
      [15, bodyEdge + (bottom ? 4 : -4)], [20, bodyEdge + (bottom ? 7 : -7)],
      [25, bodyEdge + (bottom ? 4 : -4)], [30, 200 - prices[2] + (bottom ? 7 : -7)],
    ]);
  });

  it("하나의 골로 감싸려면 꼬리에서 지나치게 멀어지는 봉에서는 선을 끊는다", () => {
    const wick = [100, 70, 99, 65, 90].map((price, i) => point(i + 1, price));
    const item = { ...candidate, neckline: wick[0], confirmed: null, retest: null,
      annotation_curves: [{ pivot_date: wick[3].date, samples: wick }] };
    const primitive = new StructurePrimitive({ ...snapshot, item }, false, wick[0].date);
    attach(primitive);
    const ctx = draw(primitive);
    expect(ctx.moveTo.mock.calls).toEqual([[10, 107], [40, 142]]);
    expect(ctx.bezierCurveTo.mock.calls.map(args => args.slice(4))).toEqual([[20, 137], [50, 117]]);
  });

  it("축 조작 없이 넥라인 교체·구조 숨김만 해도 캔버스를 다시 그린다", () => {
    const requestUpdate = vi.fn();
    const series = { requestUpdate } as unknown as SeriesAttachedParameter<Time>;
    for (const showNeckline of [true, false]) {
      const primitive = new StructurePrimitive(snapshot, showNeckline, candidate.body[0].date);
      primitive.attached(series);
      primitive.detached();
    }
    expect(requestUpdate).toHaveBeenCalledTimes(4);
  });
});
