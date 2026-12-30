// 제안 존 누르기/저장/지우기와 손가락 끌기 - 실제 TvChart에 가짜 lightweight-charts를 붙여 본다.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ComponentProps } from "react";
import type { ManualLine } from "../../types";
import { fake } from "./fakeChart";
import { addDays } from "./timeAxis";
import TvChart, { type ChartSuggestion } from "./TvChart";
import { ZonePrimitive } from "./ZonePrimitive";

vi.mock("lightweight-charts", async (original) => (await import("./fakeChart")).fakeCharts(await original<object>()));

// 한 칸 = 10px, 가격 = 300 - y. 캔들은 90~110(y 190~210)에 있다.
const makeBars = (count: number) => Array.from({ length: count }, (_, i) => (
  { time: addDays("2026-01-01", i)!, open: 100, high: 110, low: 90, close: 100, volume: 10 }));
const suggestion: ChartSuggestion = { time1: "2026-01-11", price1: 160, time2: "2026-01-31", price2: 95 };   // x 100~300, y 140~205
const asLine = (id: number, zone: ChartSuggestion) => ({
  ...zone, id, line_type: "zone", label: "존", created_at: "2026-01-01", symbol: "BTCUSDT", interval: "1d",
}) as ManualLine;
const drawn = asLine(7, { time1: "2026-01-21", price1: 170, time2: "2026-01-25", price2: 150 });   // x 200~240, y 130~150
const trend = { ...drawn, id: 8, line_type: "trend", time1: "2026-01-06", price1: 250, time2: "2026-01-16", price2: 270 } as ManualLine;

type Props = ComponentProps<typeof TvChart>;
const handlers = {
  onSelectDate: vi.fn(), onAddHorizontalLine: vi.fn(), onAddTrendLine: vi.fn(), onAddZone: vi.fn(), onFinishDrawing: vi.fn(),
  onDeleteLine: vi.fn(), onUpdateZone: vi.fn(() => Promise.resolve()), onUpdateTrend: vi.fn(() => Promise.resolve()),
  onSaveSuggestion: vi.fn<(zone: ChartSuggestion) => Promise<number>>(), onDismissSuggestion: vi.fn<(zone: ChartSuggestion) => Promise<void>>(),
};
const base: Props = {
  bars: makeBars(30), selectedDate: null, emaSeries: {}, rsiSeries: { visible: false, data: [] }, divergenceMarkers: [], divMarkerColors: {},
  marketStateBlocks: [], doublePatternLines: [], emaCrosses: [], retestZones: [], invalidationLines: [], drawMode: "select",
  lines: [drawn], zoneSuggestions: [suggestion], ...handlers,
};

let canvas: HTMLElement;
function mount(more: Partial<Props> = {}) {
  const view = render(<TvChart {...base} {...more} />);
  canvas = view.container.querySelector("canvas")!;
  Object.defineProperty(canvas.parentElement!, "clientHeight", { configurable: true, value: 320 });
  Object.defineProperty(canvas.parentElement!, "clientWidth", { configurable: true, value: 450 });
  return { ...view, update: (next: Partial<Props>) => view.rerender(<TvChart {...base} {...more} {...next} />) };
}

function fire(type: string, x: number, y: number, { touch = false, shiftKey = false, target = canvas as EventTarget } = {}) {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, shiftKey });
  Object.defineProperty(event, "pointerType", { value: touch ? "touch" : "mouse" });
  act(() => { target.dispatchEvent(event); });
  return event;
}
function click(x: number, y: number, shiftKey = false) {
  fire("pointerdown", x, y, { shiftKey });
  fire("pointerup", x, y, { shiftKey });
}
const picked = () => screen.queryByRole("toolbar", { name: "제안 존" }) !== null;
const shapePicked = () => screen.queryByRole("toolbar", { name: "도형 도구" }) !== null;
const press = async (name: string) => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })); }); };

beforeEach(() => {
  Object.values(handlers).forEach((handler) => handler.mockClear());
  handlers.onSaveSuggestion.mockResolvedValue(9);
  handlers.onDismissSuggestion.mockResolvedValue();
  Object.assign(fake, { pans: 0, shift: 0, removed: 0 });
});

describe("제안 존 누르기", () => {
  it("그린 존 > 캔들 > 제안 > 날짜 순서다", () => {
    mount();
    click(220, 145);                                   // 그린 존과 제안이 겹친 자리
    expect([shapePicked(), picked()]).toEqual([true, false]);
    click(150, 200);                                   // 제안 안이지만 그 날짜 캔들의 고가~저가
    expect([shapePicked(), picked()]).toEqual([false, false]);
    expect(handlers.onSelectDate).toHaveBeenLastCalledWith("2026-01-16");
    click(150, 170);                                   // 제안 안
    expect([shapePicked(), picked()]).toEqual([false, true]);
    expect(handlers.onSelectDate).toHaveBeenCalledTimes(1);
    click(50, 170);                                    // 제안 밖
    expect(picked()).toBe(false);
    expect(handlers.onSelectDate).toHaveBeenLastCalledWith("2026-01-06");
  });

  it("위아래로만 6px 여유가 있다", () => {
    mount();
    for (const [x, y, hit] of [[150, 134, true], [150, 133, false], [96, 170, false], [100, 170, true]] as const) {
      click(x, y);
      expect(picked()).toBe(hit);
    }
  });

  it("캔들이 없는 오른쪽 빈 공간에서도 고른다", () => {
    mount();
    click(298, 200);
    expect(picked()).toBe(true);
  });

  it("그리기 모드와 Shift + 클릭 재기는 제안 위에서도 그대로다", () => {
    const { unmount } = mount({ drawMode: "horizontal" });
    click(150, 170);
    expect(handlers.onAddHorizontalLine).toHaveBeenCalledExactlyOnceWith(130);
    expect(picked()).toBe(false);
    unmount();
    mount();
    click(150, 170, true);
    click(150, 160);
    click(150, 160);
    expect(picked()).toBe(false);
    expect(handlers.onSelectDate).not.toHaveBeenCalled();
  });

  it("읽기 전용(1W)에서는 못 고른다", () => {
    mount({ readOnly: true });
    click(150, 170);
    expect(picked()).toBe(false);
  });

  it("버튼 막대는 40px이고 차트 안에 머문다", () => {
    mount({ zoneSuggestions: [{ ...suggestion, price1: 298 }] });   // 위쪽 끝에 붙은 제안
    click(100, 100);
    const bar = screen.getByRole("toolbar", { name: "제안 존" });
    expect(Number.parseFloat(bar.style.top)).toBeGreaterThanOrEqual(4);
    expect(Number.parseFloat(bar.style.left)).toBeGreaterThanOrEqual(4);
    expect(screen.getByRole("button", { name: "저장" }).style.height).toBe("40px");
    expect(screen.getByRole("button", { name: "지우기" }).style.height).toBe("40px");
  });
});

describe("고른 상태 풀기", () => {
  const actions: [string, (update: (next: Partial<Props>) => void) => void][] = [
    ["Esc", () => fireEvent.keyDown(window, { key: "Escape" })],
    ["줌", () => fireEvent.wheel(canvas)],
    ["이동", () => { fire("pointerdown", 50, 50); fire("pointermove", 90, 50); fire("pointerup", 90, 50); }],
    ["그리기 모드", (update) => update({ drawMode: "trend" })],
    ["1W", (update) => update({ readOnly: true, bars: makeBars(4), barStepDays: 7, zoneSuggestions: [] })],
    ["새 캔들", (update) => update({ bars: makeBars(20) })],
    ["제안 끄기", (update) => update({ zoneSuggestions: [] })],
  ];
  it.each(actions)("%s", (_, act_) => {
    const { update } = mount();
    click(150, 170);
    expect(picked()).toBe(true);
    act(() => act_(update));
    expect(picked()).toBe(false);
    update({});
    expect(picked()).toBe(false);   // 되돌아와도 다시 고르지 않는다
  });

  it("그린 존도 새 캔들이 오면 풀린다", () => {
    const { update } = mount();
    click(220, 145);
    expect(shapePicked()).toBe(true);
    update({ bars: makeBars(20) });
    expect(shapePicked()).toBe(false);
  });
});

describe("저장 / 지우기", () => {
  it("저장하면 버튼이 바로 닫히고, 새 존이 오면 고른 상태가 되어 바로 끌어 고칠 수 있다", async () => {
    const { update } = mount();
    click(150, 170);
    await press("저장");
    expect(handlers.onSaveSuggestion).toHaveBeenCalledExactlyOnceWith(suggestion);
    expect([shapePicked(), picked()]).toEqual([false, false]);

    update({ lines: [drawn, asLine(9, suggestion)], zoneSuggestions: [] });
    expect([shapePicked(), picked()]).toEqual([true, false]);
    fire("pointerdown", 100, 140);                       // 왼쪽 위 꼭지점
    fire("pointermove", 80, 120, { target: window });
    fire("pointerup", 80, 120, { target: window });
    expect(handlers.onUpdateZone).toHaveBeenCalledExactlyOnceWith(9, "2026-01-09", 180, "2026-01-31", 95);
  });

  it("저장한 뒤 다른 곳을 누르면 새 존이 와도 고르지 않는다", async () => {
    const { update } = mount();
    click(150, 170);
    await press("저장");
    click(50, 50);
    update({ lines: [drawn, asLine(9, suggestion)], zoneSuggestions: [] });
    expect(shapePicked()).toBe(false);
  });

  it("저장하는 중인 제안은 그려 두지만 다시 누를 수 없다", () => {
    mount({ zoneSuggestions: [{ ...suggestion, saving: true }] });
    click(150, 170);
    expect(picked()).toBe(false);
  });

  it("지우기", async () => {
    mount();
    click(150, 170);
    await press("지우기");
    expect(handlers.onDismissSuggestion).toHaveBeenCalledExactlyOnceWith(suggestion);
    expect(handlers.onSaveSuggestion).not.toHaveBeenCalled();
    expect(picked()).toBe(false);
  });

  it.each(["저장", "지우기"])("%s 실패: 문구를 보여주고 제안은 다시 누를 수 있다", async (name) => {
    handlers.onSaveSuggestion.mockRejectedValue(new Error("요청 실패: 500"));
    handlers.onDismissSuggestion.mockRejectedValue(new Error("요청 실패: 500"));
    mount();
    click(150, 170);
    await press(name);
    expect(screen.getByRole("alert")).toHaveTextContent("요청 실패: 500");
    click(150, 170);
    expect(picked()).toBe(true);
  });
});

it("롱 진행선 위에서도 날짜 고르기, 제안 고르기, 선 긋기, 재기가 그대로다", () => {
  const longRuns = [{ start: "2026-01-02", sells: [], end: "2026-01-30", status: "open" as const, label: "롱 진행 중" }];   // y 200 근처
  const { unmount } = mount({ longRuns });
  click(50, 200);
  expect(handlers.onSelectDate).toHaveBeenLastCalledWith("2026-01-06");
  click(150, 170);
  expect(picked()).toBe(true);
  fire("pointerdown", 60, 200);
  fire("pointermove", 90, 200);
  fire("pointerup", 90, 200);
  expect(fake.pans).toBe(1);
  click(50, 200, true);
  click(80, 190);
  expect(handlers.onSelectDate).toHaveBeenCalledTimes(1);   // 재는 중이라 날짜를 고르지 않는다
  unmount();
  mount({ longRuns, drawMode: "horizontal" });
  click(50, 200);
  expect(handlers.onAddHorizontalLine).toHaveBeenCalledExactlyOnceWith(100);
});

it("제안은 그린 존보다 먼저 붙어서 아래에 깔린다", () => {
  const order: boolean[] = [];
  const spy = vi.spyOn(ZonePrimitive.prototype, "attached").mockImplementation(function (this: ZonePrimitive) {
    order.push((this as unknown as { spec: { suggested?: boolean } }).spec.suggested ?? false);
  });
  mount();
  spy.mockRestore();
  expect(order).toEqual([true, false]);
});

describe("손가락으로 끌기", () => {
  const touchMove = () => {
    const event = new Event("touchmove", { bubbles: true, cancelable: true });
    act(() => { canvas.dispatchEvent(event); });
    return event.defaultPrevented;
  };

  it("꼭지점을 끄는 동안에만 페이지 스크롤을 막는다", () => {
    mount();
    expect(touchMove()).toBe(false);
    click(220, 145);
    expect(touchMove()).toBe(false);                     // 고르기만 한 상태
    fire("pointerdown", 50, 50, { touch: true });
    expect(touchMove()).toBe(false);                     // 다른 곳을 누른 상태
    fire("pointerup", 50, 50, { touch: true });
    click(220, 145);
    fire("pointerdown", 200, 130, { touch: true });
    expect(touchMove()).toBe(true);
    fire("pointerup", 180, 110, { touch: true, target: window });
    expect(touchMove()).toBe(false);
  });

  it.each([
    ["존 꼭지점", 220, 145, 200, 130, () => handlers.onUpdateZone],
    ["추세선 끝점", 100, 40, 150, 30, () => handlers.onUpdateTrend],
  ] as const)("%s은 손가락이면 20px, 마우스면 9px까지 잡는다", (_, pickX, pickY, x, y, update) => {
    for (const [touch, off, grabbed] of [[true, 19, true], [true, 21, false], [false, 8, true], [false, 10, false]] as const) {
      update().mockClear();
      const { unmount } = mount({ lines: [drawn, trend], zoneSuggestions: [] });
      click(pickX, pickY);
      expect(shapePicked()).toBe(true);
      fire("pointerdown", x, y - off, { touch });
      fire("pointermove", x - 40, y - 25, { touch, target: window });
      fire("pointerup", x - 40, y - 25, { touch, target: window });
      expect(update()).toHaveBeenCalledTimes(grabbed ? 1 : 0);
      unmount();
    }
  });
});

it("차트 뒤 흐린 글자는 1D와 1W 모두 BTC만 쓴다", () => {
  const { unmount } = mount({});
  expect(fake.options.watermark).toMatchObject({ visible: true, text: "BTC" });
  unmount();
  mount({ barStepDays: 7 });
  expect(fake.options.watermark).toMatchObject({ visible: true, text: "BTC" });
});
