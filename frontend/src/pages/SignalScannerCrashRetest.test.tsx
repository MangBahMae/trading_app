// 급락 저점 재방문의 저점 구간과 무효선: 고른 날짜의 것만 차트와 패널에 전달되고, 주봉에는 없는지 합성 응답으로 검사한다.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import SignalScanner from "./SignalScanner";
import type { CrashLow, DashboardResponse, InvalidationLine, Timeframe } from "../types";

const crash: CrashLow = { date: "2026-06-05", low: 59130.91, top: 61000 };
const line: InvalidationLine = { price: 59130.91, end: "2026-06-11", broken: true };
const broken = "06-10 급락 저점 재방문 무효 · 59,131 아래로 마감";

function response(timeframe: Timeframe): DashboardResponse {
  const dates = ["2026-06-09", "2026-06-10", "2026-06-11"];
  return {
    candles: dates.map((date) => ({ date, open: 97, high: 99, low: 94, close: 97, volume: 300,
      ema9: null, ema20: null, ema50: null, ema200: null, rsi: null })),
    date_range: { min: dates[0], max: dates[2] }, signals: {}, manual_lines: [], divergence_markers: [],
    ...(timeframe === "1D" && {
      crash_low_by_date: { "2026-06-10": crash }, invalidation_lines_by_date: { "2026-06-10": [line] },
      invalidated_by_date: { "2026-06-11": [broken] },
    }),
  };
}

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn(async (_refresh: boolean, timeframe: Timeframe) => response(timeframe)),
  addHorizontalLine: vi.fn(), addTrendLine: vi.fn(), addZone: vi.fn(), deleteLine: vi.fn(), updateTrend: vi.fn(), updateZone: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate, crashLow, invalidationLines }: {
    onSelectDate: (date: string) => void; crashLow: CrashLow | null; invalidationLines: InvalidationLine[];
  }) => (
    <div>
      <output data-testid="chart-props">{JSON.stringify({ crashLow, invalidationLines })}</output>
      <button onClick={() => onSelectDate("2026-06-10")}>2026-06-10 선택</button>
    </div>
  ),
}));

it("고른 날짜의 저점 구간과 무효선만 차트에, 무효된 날의 문구만 패널에 나오고, 주봉에는 없다", async () => {
  const user = userEvent.setup();
  render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByText(/데이터 범위:/);
  const chart = () => JSON.parse(screen.getByTestId("chart-props").textContent!);
  const none = { crashLow: null, invalidationLines: [] };

  expect(chart()).toEqual(none);                    // 처음엔 최신 날짜 - 신호는 없고, 앞의 신호가 무효된 날이다
  expect(screen.getByText(broken)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "2026-06-10 선택" }));
  expect(chart()).toEqual({ crashLow: crash, invalidationLines: [line] });
  expect(screen.queryByText(broken)).toBeNull();

  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect([chart(), screen.queryByText(broken)]).toEqual([none, null]);
  await user.click(screen.getByRole("button", { name: "2026-06-10 선택" }));
  expect(chart()).toEqual(none);
});
