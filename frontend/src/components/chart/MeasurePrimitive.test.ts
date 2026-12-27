import { describe, expect, it, vi } from "vitest";
import { THEME } from "./chartTheme";
import type { MeasurePoint } from "./measure";
import { MeasurePrimitive } from "./MeasurePrimitive";
import { addDays, createTimeAxis, makeBarIndex } from "./timeAxis";

const bars = Array.from({ length: 20 }, (_, i) => ({ time: addDays("2026-11-01", i)!, volume: 10 }));
const LABEL = { width: 76, height: 59 };   // 글자 너비 60 + 여백

// 한 칸 = 10px * zoom, 가격 = 300 - y
function draw(start: MeasurePoint, end: MeasurePoint, zoom = 1) {
  const texts: string[] = [], rects: { box: number[]; color: string }[] = [];
  const ctx = {
    fillStyle: "", strokeStyle: "", font: "", textAlign: "", textBaseline: "", lineWidth: 0,
    setLineDash: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), stroke: vi.fn(),
    measureText: () => ({ width: 60 }),
    fillRect: (...box: number[]) => { rects.push({ box, color: ctx.fillStyle }); },
    fillText: (text: string) => { texts.push(text); },
  };
  const index = makeBarIndex(bars.map((b) => b.time));
  const primitive = new MeasurePrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 300 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<MeasurePrimitive["attached"]>[0]);
  primitive.setData(bars, index, createTimeAxis(index, {
    logicalToCoordinate: (l) => l * 10 * zoom, coordinateToLogical: (x) => x / 10 / zoom,
  }));
  const paint = () => primitive.paneViews()[0].renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 400, height: 300 } }),
  } as never);
  paint();
  expect(rects).toEqual([]);            // 재지 않을 때는 아무것도 안 그린다
  primitive.setRange({ start, end });
  paint();
  const drawn = { rects: [...rects], texts, arrows: ctx.stroke.mock.calls.length };
  primitive.setRange(null);
  paint();
  expect(rects).toHaveLength(drawn.rects.length);
  return drawn;
}

const low = { time: "2026-11-06", price: 100 }, high = { time: "2026-11-16", price: 150 };

describe("등락률 네모", () => {
  it("오르면 파란 네모와 화살표 둘, 숫자 상자는 위", () => {
    expect(draw(low, high)).toEqual({
      rects: [
        { box: [50, 150, 100, 50], color: THEME.measure.up.fill },
        { box: [62, 150 - 8 - LABEL.height, LABEL.width, LABEL.height], color: THEME.measure.up.strong },
      ],
      texts: ["+50.00 (+50.00%)", "10봉, 10일", "거래량 110.00"], arrows: 2,
    });
  });

  it("내리면 빨간 네모, 숫자 상자는 아래", () => {
    const { rects } = draw(high, { ...low, price: 120 });
    expect(rects).toEqual([
      { box: [50, 150, 100, 30], color: THEME.measure.down.fill },
      { box: [62, 188, LABEL.width, LABEL.height], color: THEME.measure.down.strong },
    ]);
  });

  it("같은 높이는 파랑이다", () => {
    expect(draw(low, { ...high, price: 100 }).rects[0].color).toBe(THEME.measure.up.fill);
    expect(draw(low, low)).toMatchObject({ texts: ["0.00 (0.00%)", "0봉, 0일", "거래량 10.00"], arrows: 0 });
  });

  it("확대하면 같은 날짜와 가격의 새 좌표에 그린다", () => {
    expect(draw(low, high, 2).rects[0].box).toEqual([100, 150, 200, 50]);
  });
});
