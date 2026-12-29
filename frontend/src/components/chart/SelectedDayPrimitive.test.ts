import { describe, expect, it } from "vitest";
import { buildCandleData, buildVolumeData } from "./chartLogic";
import { THEME } from "./chartTheme";
import { SelectedDayPrimitive } from "./SelectedDayPrimitive";
import { createTimeAxis, makeBarIndex } from "./timeAxis";

const DAYS = ["2026-11-19", "2026-11-20", "2026-11-21"];

function draw(date: string | null, spacing = 10) {
  const rects: unknown[] = [];
  const context = { fillStyle: "", fillRect: (...rect: number[]) => { rects.push([context.fillStyle, ...rect]); } };
  const primitive = new SelectedDayPrimitive();
  primitive.setData(date, createTimeAxis(makeBarIndex(DAYS), { logicalToCoordinate: (l) => 50 + l * spacing, coordinateToLogical: (x) => (x - 50) / spacing }));
  const [view] = primitive.paneViews();
  view.renderer()!.draw({ useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context, mediaSize: { width: 450, height: 300 } }) } as never);
  return { rects, zOrder: view.zOrder!() };
}

describe("고른 날짜 표시", () => {
  it("캔들 뒤에 한 칸 너비의 세로 띠를 차트 높이만큼 깐다. 마지막 캔들도 같다", () => {
    expect(draw("2026-11-20")).toEqual({ rects: [[THEME.selectedDay, 55, 0, 10, 300]], zOrder: "bottom" });
    expect(draw("2026-11-21").rects).toEqual([[THEME.selectedDay, 65, 0, 10, 300]]);
  });

  it("축소해도 3px은 되고, 고른 날짜가 없으면 그리지 않는다", () => {
    expect(draw("2026-11-20", 1).rects).toEqual([[THEME.selectedDay, 49.5, 0, 3, 300]]);
    expect(draw(null).rects).toEqual([]);
  });

  it("고른 날짜가 있어도 캔들에는 따로 색을 넣지 않는다. 거래량만 고른 날이 진하다", () => {
    const bars = DAYS.map((time, i) => ({ time, open: 100, high: 110, low: 90, close: i === 1 ? 95 : 105, volume: 1 }));
    expect(buildCandleData(bars)[1]).toEqual({ time: DAYS[1], open: 100, high: 110, low: 90, close: 95 });
    expect(buildVolumeData(bars, DAYS[1]).map((bar) => bar.color)).toEqual([THEME.volumeUp, THEME.volumeSelectedDown, THEME.volumeUp]);
    expect(buildVolumeData(bars, DAYS[0]).map((bar) => bar.color)).toEqual([THEME.volumeSelectedUp, THEME.volumeDown, THEME.volumeUp]);
  });
});
