// 테스트용 가짜 lightweight-charts - 실제 TvChart를 jsdom에서 돌려 클릭/끌기를 검사한다.
// 한 칸 = 10px, 가격 = 300 - y. 차트까지 넘어온 pointerdown만 클릭/끌기로 처리한다(실제 라이브러리의 mousedown에 해당).
import { addDays } from "./timeAxis";

export const fake = {
  click: null as null | ((param: unknown) => void),
  options: {} as Record<string, unknown>,
  pans: 0,
  shift: 0,       // 차트를 옮긴 칸 수
  removed: 0,
};

export function fakeCharts<T extends object>(original: T) {
  const api = (own: object) => new Proxy(own as Record<string, unknown>, {
    get: (target, key: string) => (key in target ? target[key] : () => undefined),
  });
  return {
    ...original,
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
}
