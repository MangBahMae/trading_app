// Shift + 클릭 등락률 재기가 차트의 다른 클릭(날짜, 선·존, 그리기)과 부딪히지 않는지 - 실제 TvChart에 가짜 lightweight-charts를 붙여 본다.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ComponentProps } from "react";
import type { ManualLine } from "../../types";
import { MeasurePrimitive } from "./MeasurePrimitive";
import type { MeasureRange } from "./measure";
import { addDays } from "./timeAxis";
import TvChart from "./TvChart";

// 가짜 차트: 한 칸 = 10px, 가격 = 300 - y. 차트까지 넘어온 pointerdown만 클릭/끌기로 처리한다(실제 라이브러리의 mousedown에 해당).
const fake = vi.hoisted(() => ({
  click: null as null | ((param: unknown) => void),
  options: {} as Record<string, unknown>,
  pans: 0,
  shift: 0,       // 차트를 옮긴 칸 수
  removed: 0,
}));

vi.mock("lightweight-charts", async (original) => {
  const api = (own: object) => new Proxy(own as Record<string, unknown>, {
    get: (target, key: string) => (key in target ? target[key] : () => undefined),
  });
  return {
    ...(await original<object>()),
    createChart: (container: HTMLElement, options: Record<string, unknown>) => {
      fake.options = { ...options };
      const series = () => api({
        attachPrimitive: (p: { attached?: (param: unknown) => void }) => p.attached?.({ series: series(), requestUpdate: () => {} }),
        priceToCoordinate: (price: number) => 300 - price,
        coordinateToPrice: (y: number) => 300 - y,
        createPriceLine: () => ({}),
      });
      const timeScale = api({
        width: () => 400, height: () => 20,
        logicalToCoordinate: (l: number) => (l + fake.shift) * 10,
        coordinateToLogical: (x: number) => x / 10 - fake.shift,
        getVisibleLogicalRange: () => null,
      });
      const canvas = container.appendChild(document.createElement("canvas"));
      let down: { x: number; y: number } | null = null;
      canvas.addEventListener("pointerdown", (e) => { if (e.button === 0) down = { x: e.clientX, y: e.clientY }; });
      canvas.addEventListener("pointerup", (e) => {
        if (!down) return;
        const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5;
        down = null;
        if (moved && fake.options.handleScroll) fake.pans += 1;
        if (!moved) fake.click?.({ point: { x: e.clientX, y: e.clientY }, time: addDays("2026-01-01", Math.round(e.clientX / 10 - fake.shift)) });
      });
      return api({
        addCandlestickSeries: series, addHistogramSeries: series, addLineSeries: series,
        priceScale: () => api({}), timeScale: () => timeScale,
        options: () => fake.options,
        applyOptions: (next: object) => { Object.assign(fake.options, next); },
        subscribeClick: (handler: (param: unknown) => void) => { fake.click = handler; },
        remove: () => { fake.removed += 1; canvas.remove(); },
      });
    },
  };
});

const makeBars = (count: number) => Array.from({ length: count }, (_, i) => (
  { time: addDays("2026-01-01", i)!, open: 100, high: 110, low: 90, close: 100, volume: 10 }));
const zone = {
  id: 7, line_type: "zone", time1: "2026-01-11", price1: 200, time2: "2026-01-21", price2: 150, label: "존", created_at: "2026-01-01",
} as ManualLine;

type Props = ComponentProps<typeof TvChart>;
const handlers = {
  onSelectDate: vi.fn(), onAddHorizontalLine: vi.fn(), onAddTrendLine: vi.fn(), onAddZone: vi.fn(), onFinishDrawing: vi.fn(),
  onDeleteLine: vi.fn(), onUpdateZone: vi.fn(() => Promise.resolve()), onUpdateTrend: vi.fn(() => Promise.resolve()),
};
const base: Props = {
  bars: makeBars(30), selectedDate: null, emaSeries: {}, rsiSeries: { visible: false, data: [] }, divergenceMarkers: [], divMarkerColors: {},
  marketStateBlocks: [], doublePatternLines: [], emaCrosses: [], retestZones: [], invalidationLines: [], drawMode: "select",
  lines: [], ...handlers,
};

let range: MeasureRange | null = null;
let canvas: HTMLElement;

function mount(more: Partial<Props> = {}) {
  const view = render(<TvChart {...base} {...more} />);
  canvas = view.container.querySelector("canvas")!;
  Object.defineProperty(canvas.parentElement!, "clientHeight", { configurable: true, value: 320 });
  Object.defineProperty(canvas.parentElement!, "clientWidth", { configurable: true, value: 450 });
  return { ...view, update: (next: Partial<Props>) => view.rerender(<TvChart {...base} {...more} {...next} />) };
}

// jsdom에는 PointerEvent가 없을 수 있어 MouseEvent로 보낸다.
function fire(type: string, x: number, y: number, shiftKey = false) {
  act(() => { canvas.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, shiftKey })); });
}
const move = (x: number, y: number) => fire("pointermove", x, y);
function click(x: number, y: number, shift = false) {
  fire("pointerdown", x, y, shift);
  fire("pointerup", x, y, shift);
}
function drag(from: [number, number], to: [number, number], shift = false) {
  fire("pointerdown", ...from, shift);
  move(...to);
  fire("pointerup", ...to, shift);
}
const escape = () => fireEvent.keyDown(window, { key: "Escape" });
const point = (day: number, price: number) => ({ time: addDays("2026-01-01", day), price });

beforeEach(() => {
  vi.restoreAllMocks();
  Object.values(handlers).forEach((handler) => handler.mockClear());
  Object.assign(fake, { pans: 0, shift: 0, removed: 0 });
  range = null;
  vi.spyOn(MeasurePrimitive.prototype, "setRange").mockImplementation((next) => { range = next; });
});

describe("Shift + 클릭 등락률 재기", () => {
  it("시작 -> 고정 -> 지우기 동안 날짜를 고르지 않고, 지운 다음 클릭부터 고른다", () => {
    mount();
    click(50, 200, true);
    move(150, 100);
    expect(range).toEqual({ start: point(5, 100), end: point(15, 200) });
    click(200, 50);
    expect(range).toEqual({ start: point(5, 100), end: point(20, 250) });
    move(100, 100);
    expect(range).toEqual({ start: point(5, 100), end: point(20, 250) });
    click(100, 100);
    expect(range).toBeNull();
    expect(handlers.onSelectDate).not.toHaveBeenCalled();
    click(100, 100);
    expect(handlers.onSelectDate).toHaveBeenCalledExactlyOnceWith("2026-01-11");
  });

  it("고정된 뒤 Shift + 클릭하면 새로 잰다", () => {
    mount();
    click(50, 200, true);
    click(150, 100);
    click(100, 150, true);
    expect(range).toEqual({ start: point(10, 150), end: point(10, 150) });
    move(120, 150);
    expect(range?.end).toEqual(point(12, 150));
  });

  it("Esc는 재는 중이든 고정된 뒤든 지운다", () => {
    mount();
    click(50, 200, true);
    escape();
    expect(range).toBeNull();
    move(150, 100);
    expect(range).toBeNull();
    drag([50, 200], [150, 100], true);
    expect(range).not.toBeNull();
    escape();
    expect(range).toBeNull();
    expect(handlers.onFinishDrawing).not.toHaveBeenCalled();
  });

  it("누르고 있는 중에 Esc로 지워도 놓을 때 날짜를 고르지 않는다", () => {
    mount();
    drag([50, 200], [150, 100], true);
    fire("pointerdown", 100, 100);
    escape();
    fire("pointerup", 100, 100);
    expect(handlers.onSelectDate).not.toHaveBeenCalled();
  });

  it("Shift로 끌었다 놓으면 고정되고 차트는 움직이지 않는다. 놓으면 다시 끌어 옮길 수 있다", () => {
    mount();
    fire("pointerdown", 50, 200, true);
    move(150, 100);
    expect(fake.options).toMatchObject({ handleScroll: false, handleScale: false });
    fire("pointerup", 150, 100, true);
    expect(fake.options).toMatchObject({ handleScroll: true, handleScale: true });
    expect([range, fake.pans]).toEqual([{ start: point(5, 100), end: point(15, 200) }, 0]);
    drag([200, 200], [250, 200]);
    expect([range, fake.pans]).toEqual([{ start: point(5, 100), end: point(15, 200) }, 1]);      // 끌어 옮겨도 안 지운다
  });

  it("차트 밖에서 놓으면 가장자리까지 잰다", () => {
    mount();
    drag([50, 200], [900, -50], true);
    expect(range).toEqual({ start: point(5, 100), end: point(40, 300) });
  });

  it("첫 캔들 왼쪽은 무시하고, 미래 빈 공간은 잰다", () => {
    mount();
    fake.shift = 5;
    click(20, 200, true);
    expect(range).toBeNull();
    click(100, 200, true);
    click(390, 100);
    expect(range).toEqual({ start: point(5, 100), end: point(34, 200) });
    expect(handlers.onSelectDate).not.toHaveBeenCalled();
  });

  it("그린 존 위에서도 존을 고르지 않는다. 고른 존의 꼭지점 위에서도 재기가 먼저다", () => {
    mount({ lines: [zone] });
    click(150, 100, true);                                               // 존의 위쪽 변
    click(150, 100);
    click(150, 100);
    expect(screen.queryByRole("toolbar", { name: "도형 도구" })).toBeNull();
    expect(range).toBeNull();
    click(150, 100);                                                     // 재지 않을 때는 지금처럼 고른다
    expect(screen.getByRole("toolbar", { name: "도형 도구" })).toBeInTheDocument();
    drag([100, 100], [130, 120], true);                                  // 왼쪽 위 꼭지점
    expect(range).toEqual({ start: point(10, 200), end: point(13, 180) });
    expect(handlers.onUpdateZone).not.toHaveBeenCalled();
    expect(handlers.onSelectDate).not.toHaveBeenCalled();
  });

  it("Shift 없이 끄는 존 꼭지점 수정은 지금과 같다", () => {
    mount({ lines: [zone] });
    click(150, 100);
    fire("pointerdown", 100, 100);
    act(() => { window.dispatchEvent(new MouseEvent("pointermove", { clientX: 130, clientY: 80 })); });
    act(() => { window.dispatchEvent(new MouseEvent("pointerup", { clientX: 130, clientY: 80 })); });
    expect(handlers.onUpdateZone).toHaveBeenCalledExactlyOnceWith(7, "2026-01-14", 220, "2026-01-21", 150);
    expect(range).toBeNull();
  });

  it.each(["horizontal", "trend", "zone"] as const)("그리기 모드(%s)에서는 Shift + 클릭도 그리기다", (drawMode) => {
    mount({ drawMode });
    click(50, 200, true);
    if (drawMode !== "horizontal") click(150, 100, true);
    expect(range).toBeNull();
    const add = { horizontal: handlers.onAddHorizontalLine, trend: handlers.onAddTrendLine, zone: handlers.onAddZone }[drawMode];
    expect(add).toHaveBeenCalledOnce();
  });

  it.each([
    ["그리기 모드", { drawMode: "trend" as const }],
    ["기간", { bars: makeBars(20) }],
    ["1D/1W", { bars: makeBars(20), barStepDays: 7, readOnly: true }],
  ])("%s를 바꾸면 재는 중이든 고정된 뒤든 지운다", (_, next) => {
    for (const fix of [false, true]) {
      const { update, unmount } = mount();
      click(50, 200, true);
      if (fix) click(150, 100);
      expect(range).not.toBeNull();
      update(next);
      expect(range).toBeNull();
      unmount();
    }
  });

  it("고른 날짜나 지표만 바뀌면 그대로 둔다", () => {
    const { update } = mount();
    click(50, 200, true);
    update({ selectedDate: "2026-01-05", rsiSeries: { visible: true, data: [] } });
    expect(range).not.toBeNull();
  });

  it("읽기 전용(주봉)에서도 잰다", () => {
    mount({ readOnly: true, barStepDays: 7, bars: makeBars(4).map((bar, i) => ({ ...bar, time: addDays("2026-01-05", i * 7)! })) });
    drag([10, 200], [30, 100], true);
    expect(range).toEqual({ start: { time: "2026-01-12", price: 100 }, end: { time: "2026-01-26", price: 200 } });
  });

  it("끄는 중에 차트가 지워지면 상태와 리스너를 정리한다", () => {
    const { unmount } = mount();
    fire("pointerdown", 50, 200, true);
    unmount();
    expect([range, fake.removed, fake.options.handleScroll]).toEqual([null, 1, true]);
    const calls = vi.mocked(MeasurePrimitive.prototype.setRange).mock.calls.length;
    escape();
    act(() => { window.dispatchEvent(new Event("blur")); });
    expect(vi.mocked(MeasurePrimitive.prototype.setRange).mock.calls.length).toBe(calls);
  });
});
