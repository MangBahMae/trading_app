import { describe, expect, it, vi } from "vitest";
import type { CrashLow } from "../../types";
import { THEME } from "./chartTheme";
import { CrashZonePrimitive } from "./CrashZonePrimitive";
import { createTimeAxis, makeBarIndex } from "./timeAxis";

const DAYS = Array.from({ length: 10 }, (_, i) => `2026-06-${String(i + 5).padStart(2, "0")}`);   // 6/5 ~ 6/14
const CRASH: CrashLow = { date: "2026-06-05", low: 80, top: 82 };

function draw(date: string | null, crash: CrashLow | null, days = DAYS) {
  const context = { fillStyle: "", fillRect: vi.fn() };
  const primitive = new CrashZonePrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 200 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<CrashZonePrimitive["attached"]>[0]);
  // 한 칸 = 10px, 첫 캔들은 x = 100
  const axis = createTimeAxis(makeBarIndex(days), { logicalToCoordinate: (l) => 100 + l * 10, coordinateToLogical: (x) => (x - 100) / 10 });
  primitive.setData(date, crash, axis);
  const [view] = primitive.paneViews();
  view.renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context, mediaSize: { width: 450, height: 300 } }),
  } as unknown as Parameters<NonNullable<ReturnType<typeof view["renderer"]>>["draw"]>[0]);
  return { rects: context.fillRect.mock.calls, color: context.fillStyle, zOrder: view.zOrder!() };
}

describe("급락 저점 띠", () => {
  it("급락 저점 캔들부터 고른 날짜까지 꼬리 끝~몸통 아래를 캔들 아래에 흐린 회색으로 깐다", () => {
    expect(draw("2026-06-10", CRASH)).toEqual({ rects: [[100, 118, 50, 2]], color: THEME.crashZone, zOrder: "bottom" });
  });

  it("급락 저점이 표시 기간보다 앞이면 왼쪽 끝부터 그린다", () => {
    expect(draw("2026-06-10", CRASH, DAYS.slice(3)).rects).toEqual([[0, 118, 120, 2]]);
  });

  it("신호가 없는 날, 날짜를 안 고른 때, 표시 기간 밖의 날은 그리지 않는다", () => {
    expect(draw("2026-06-10", null).rects).toEqual([]);
    expect(draw(null, CRASH).rects).toEqual([]);
    expect(draw("2026-06-10", CRASH, DAYS.slice(6)).rects).toEqual([]);
  });
});
