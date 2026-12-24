import { describe, expect, it, vi } from "vitest";
import type { EmaCross } from "../../types";
import { THEME } from "./chartTheme";
import { CrossNoticePrimitive } from "./CrossNoticePrimitive";
import { createTimeAxis, makeBarIndex } from "./timeAxis";

const DAYS = Array.from({ length: 10 }, (_, i) => `2026-11-${String(i + 1).padStart(2, "0")}`);   // 11/1 ~ 11/10
const notice = (kind: EmaCross["kind"], price: number): EmaCross => ({ kind, status: "notice", price, text: "예고" });

function draw(date: string | null, crosses: EmaCross[]) {
  const colors: string[] = [];
  const ctx = {
    strokeStyle: "", lineWidth: 0,
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), setLineDash: vi.fn(),
    stroke: vi.fn(() => { colors.push(ctx.strokeStyle); }), fillText: vi.fn(), strokeText: vi.fn(),
  };
  const primitive = new CrossNoticePrimitive();
  primitive.attached({
    series: { priceToCoordinate: (p: number) => 200 - p }, requestUpdate: vi.fn(),
  } as unknown as Parameters<CrossNoticePrimitive["attached"]>[0]);
  // 한 칸 = 10px
  const axis = createTimeAxis(makeBarIndex(DAYS), { logicalToCoordinate: (l) => l * 10, coordinateToLogical: (x) => x / 10 });
  primitive.setData(date, crosses, axis);
  primitive.paneViews()[0].renderer()!.draw({
    useMediaCoordinateSpace: (f: (scope: unknown) => void) => f({ context: ctx, mediaSize: { width: 450, height: 300 } }),
  } as unknown as Parameters<NonNullable<ReturnType<ReturnType<CrossNoticePrimitive["paneViews"]>[number]["renderer"]>>["draw"]>[0]);
  return { ...ctx, colors };
}

describe("크로스 예고 점선", () => {
  it("고른 캔들부터 오른쪽 5칸까지 필요 종가 높이에 얇은 점선을 긋는다. 글자는 쓰지 않는다", () => {
    const ctx = draw("2026-11-03", [notice("dead", 80)]);
    expect(ctx.moveTo.mock.calls).toEqual([[20, 120]]);
    expect(ctx.lineTo.mock.calls).toEqual([[70, 120]]);
    expect(ctx.lineWidth).toBe(1);
    expect(ctx.setLineDash.mock.calls).toEqual([[[2, 2]]]);
    expect(ctx.fillText).not.toHaveBeenCalled();
    expect(ctx.strokeText).not.toHaveBeenCalled();
  });

  it("마지막 캔들이면 오른쪽 빈 공간으로 이어진다", () => {
    const ctx = draw("2026-11-10", [notice("golden", 80)]);
    expect([ctx.moveTo.mock.calls, ctx.lineTo.mock.calls]).toEqual([[[90, 120]], [[140, 120]]]);
  });

  it("데드는 빨강 계열, 골든은 초록 계열이다", () => {
    expect(draw("2026-11-03", [notice("dead", 80), notice("golden", 90)]).colors).toEqual([THEME.emaCross.dead, THEME.emaCross.golden]);
  });

  it("이미 난 크로스, 표시가 없는 날, 날짜를 안 고른 때는 긋지 않는다", () => {
    const crossed: EmaCross = { kind: "dead", status: "crossed", price: null, text: "발생" };
    expect(draw("2026-11-03", [crossed]).stroke).not.toHaveBeenCalled();
    expect(draw("2026-11-03", []).stroke).not.toHaveBeenCalled();
    expect(draw(null, [notice("dead", 80)]).stroke).not.toHaveBeenCalled();
  });
});
