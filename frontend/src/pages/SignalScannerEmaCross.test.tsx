// 골든/데드크로스: 고른 날짜의 표시가 패널과 차트에 같이 전달되고, 주봉에는 없는지 합성 응답으로 검사한다.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { noteRows } from "../test-fixtures/dailyPanel";
import SignalScanner from "./SignalScanner";
import type { DashboardResponse, EmaCross, Timeframe } from "../types";

const notice: EmaCross = {
  kind: "dead", status: "notice", price: 63948.4, text: "데드크로스 예고 (50/200) · 내일 63,948 아래로 마감하면 발생 (-1.5%)",
};
const crossed: EmaCross = { kind: "dead", status: "crossed", price: null, text: "데드크로스 발생 (50/200)" };

function response(timeframe: Timeframe): DashboardResponse {
  const dates = ["2026-11-16", "2026-11-17", "2026-11-18"];
  return {
    candles: dates.map((date) => ({ date, open: 97, high: 99, low: 94, close: 97, volume: 300,
      ema9: null, ema20: null, ema50: null, ema200: null, rsi: null })),
    date_range: { min: dates[0], max: dates[2] }, signals: {}, manual_lines: [], divergence_markers: [],
    ...(timeframe === "1D" && { ema_cross_by_date: { "2026-11-17": [notice], "2026-11-18": [crossed] } }),
  };
}

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn(async (_refresh: boolean, timeframe: Timeframe) => response(timeframe)),
  addHorizontalLine: vi.fn(), addTrendLine: vi.fn(), addZone: vi.fn(), deleteLine: vi.fn(), updateTrend: vi.fn(), updateZone: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate, emaCrosses }: { onSelectDate: (date: string) => void; emaCrosses: EmaCross[] }) => (
    <div>
      <output data-testid="chart-crosses">{JSON.stringify(emaCrosses)}</output>
      {["2026-11-16", "2026-11-17"].map((date) => <button key={date} onClick={() => onSelectDate(date)}>{date} 선택</button>)}
    </div>
  ),
}));

it("고른 날짜의 크로스만 패널과 차트에 나오고, 주봉에는 없다", async () => {
  const user = userEvent.setup();
  render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByTitle(/데이터 범위:/);
  const chart = () => JSON.parse(screen.getByTestId("chart-crosses").textContent!);
  const texts = () => noteRows().filter((text) => text.includes("크로스"));

  expect([texts(), chart()]).toEqual([[crossed.text], [crossed]]);   // 처음엔 최신 날짜
  await user.click(screen.getByRole("button", { name: "2026-11-17 선택" }));
  expect([texts(), chart()]).toEqual([[notice.text], [notice]]);
  await user.click(screen.getByRole("button", { name: "2026-11-16 선택" }));
  expect([texts(), chart()]).toEqual([[], []]);

  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect([texts(), chart()]).toEqual([[], []]);
});
