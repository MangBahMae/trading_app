// 급락 저점·직전 고점 재방문의 구간 띠와 무효선, RSI2 눌림 종료: 고른 날짜의 것만 차트와 패널에 전달되고, 주봉에는 없는지 합성 응답으로 검사한다.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import SignalScanner from "./SignalScanner";
import type { DashboardResponse, InvalidationLine, RetestZone, Timeframe } from "../types";

const crash: RetestZone = { date: "2026-06-05", low: 59130.91, top: 61000 };
const peak: RetestZone = { date: "2026-06-01", low: 86620, top: 87395.67 };
const line: InvalidationLine = { price: 59130.91, end: "2026-06-11", broken: true };
const shortLine: InvalidationLine = { price: 87395.67, end: "2026-06-11", broken: false };
const broken = "06-10 급락 저점 재방문 무효 · 59,131 아래로 마감";
const rsi2End = "RSI2 눌림 종료 · 06-08 신호";

function response(timeframe: Timeframe): DashboardResponse {
  const dates = ["2026-06-09", "2026-06-10", "2026-06-11"];
  return {
    candles: dates.map((date) => ({ date, open: 97, high: 99, low: 94, close: 97, volume: 300,
      ema9: null, ema20: null, ema50: null, ema200: null, rsi: null })),
    date_range: { min: dates[0], max: dates[2] }, signals: {}, manual_lines: [], divergence_markers: [],
    ...(timeframe === "1D" && {
      crash_low_by_date: { "2026-06-10": crash }, prior_high_by_date: { "2026-06-09": peak, "2026-06-10": peak },
      invalidation_lines_by_date: { "2026-06-09": [shortLine], "2026-06-10": [line, shortLine] },
      invalidated_by_date: { "2026-06-11": [broken] }, rsi2_end_by_date: { "2026-06-11": rsi2End },
    }),
  };
}

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn(async (_refresh: boolean, timeframe: Timeframe) => response(timeframe)),
  addHorizontalLine: vi.fn(), addTrendLine: vi.fn(), addZone: vi.fn(), deleteLine: vi.fn(), updateTrend: vi.fn(), updateZone: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate, retestZones, invalidationLines }: {
    onSelectDate: (date: string) => void; retestZones: RetestZone[]; invalidationLines: InvalidationLine[];
  }) => (
    <div>
      <output data-testid="chart-props">{JSON.stringify({ retestZones, invalidationLines })}</output>
      {["2026-06-09", "2026-06-10"].map((date) => <button key={date} onClick={() => onSelectDate(date)}>{date} 선택</button>)}
    </div>
  ),
}));

it("고른 날짜의 재방문 구간과 무효선만 차트에, 무효된 날의 문구만 패널에 나오고, 주봉에는 없다", async () => {
  const user = userEvent.setup();
  render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByTitle(/데이터 범위:/);
  const chart = () => JSON.parse(screen.getByTestId("chart-props").textContent!);
  const none = { retestZones: [], invalidationLines: [] };

  expect(chart()).toEqual(none);                    // 처음엔 최신 날짜 - 신호는 없고, 앞의 신호가 무효된 날이다
  expect(screen.getByText(broken)).toBeInTheDocument();
  expect(screen.getByText(rsi2End)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "2026-06-09 선택" }));
  expect(chart()).toEqual({ retestZones: [peak], invalidationLines: [shortLine] });
  await user.click(screen.getByRole("button", { name: "2026-06-10 선택" }));
  expect(chart()).toEqual({ retestZones: [crash, peak], invalidationLines: [line, shortLine] });
  expect([screen.queryByText(broken), screen.queryByText(rsi2End)]).toEqual([null, null]);

  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect([chart(), screen.queryByText(broken), screen.queryByText(rsi2End)]).toEqual([none, null, null]);
  await user.click(screen.getByRole("button", { name: "2026-06-10 선택" }));
  expect(chart()).toEqual(none);
});
