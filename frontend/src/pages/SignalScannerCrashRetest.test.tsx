// 급락 저점 재방문: 고른 날짜의 저점 구간이 차트에 전달되고, 주봉에는 없는지 합성 응답으로 검사한다.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import SignalScanner from "./SignalScanner";
import type { CrashLow, DashboardResponse, Timeframe } from "../types";

const crash: CrashLow = { date: "2026-06-05", low: 59130.91, top: 61000 };

function response(timeframe: Timeframe): DashboardResponse {
  const dates = ["2026-06-09", "2026-06-10", "2026-06-11"];
  return {
    candles: dates.map((date) => ({ date, open: 97, high: 99, low: 94, close: 97, volume: 300,
      ema9: null, ema20: null, ema50: null, ema200: null, rsi: null })),
    date_range: { min: dates[0], max: dates[2] }, signals: {}, manual_lines: [], divergence_markers: [],
    ...(timeframe === "1D" && { crash_low_by_date: { "2026-06-10": crash } }),
  };
}

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn(async (_refresh: boolean, timeframe: Timeframe) => response(timeframe)),
  addHorizontalLine: vi.fn(), addTrendLine: vi.fn(), addZone: vi.fn(), deleteLine: vi.fn(), updateTrend: vi.fn(), updateZone: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate, crashLow }: { onSelectDate: (date: string) => void; crashLow: CrashLow | null }) => (
    <div>
      <output data-testid="chart-crash-low">{JSON.stringify(crashLow)}</output>
      <button onClick={() => onSelectDate("2026-06-10")}>2026-06-10 선택</button>
    </div>
  ),
}));

it("고른 날짜의 급락 저점만 차트에 전달하고, 주봉에는 없다", async () => {
  const user = userEvent.setup();
  render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByText(/데이터 범위:/);
  const chart = () => JSON.parse(screen.getByTestId("chart-crash-low").textContent!);

  expect(chart()).toBeNull();                       // 처음엔 최신 날짜 - 신호가 없다
  await user.click(screen.getByRole("button", { name: "2026-06-10 선택" }));
  expect(chart()).toEqual(crash);

  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  await user.click(screen.getByRole("button", { name: "2026-06-10 선택" }));
  expect(chart()).toBeNull();
});
