// 더블 패턴 문구: "패턴 꺼짐"이어도 일봉 버튼의 괄호 숫자에 들어가고(펼친 근거와 같게), 주봉에는 없는지 합성 응답으로 검사한다.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { indicator } from "../test-fixtures/indicators";
import SignalScanner from "./SignalScanner";
import type { DashboardResponse, DoublePatternLine, Timeframe } from "../types";

const text = "더블탑 만드는 중 · 고점 87,000 · 완성선 80,000";
const line: DoublePatternLine = {
  side: "short", status: "forming", small: false, height: 7000, neckline: 80000,
  points: [{ date: "2026-10-04", price: 87000 }, { date: "2026-10-05", price: 80000 }],
};

function response(timeframe: Timeframe): DashboardResponse {
  const dates = ["2026-10-04", "2026-10-05"];
  return {
    candles: dates.map((date) => ({ date, open: 97, high: 99, low: 94, close: 97, volume: 300,
      ema9: null, ema20: null, ema50: null, ema200: null, rsi: null })),
    date_range: { min: dates[0], max: dates[1] }, signals: {}, manual_lines: [], divergence_markers: [],
    ...(timeframe === "1D" && { double_pattern_by_date: { "2026-10-05": { short: text } }, double_pattern_lines: [line] }),
  };
}

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn(async (_refresh: boolean, timeframe: Timeframe) => response(timeframe)),
  addHorizontalLine: vi.fn(), addTrendLine: vi.fn(), addZone: vi.fn(), deleteLine: vi.fn(), updateTrend: vi.fn(), updateZone: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate, doublePatternLines }: { onSelectDate: (date: string) => void; doublePatternLines: DoublePatternLine[] }) => (
    <div>
      <output data-testid="chart-patterns">{doublePatternLines.length}</output>
      <button onClick={() => onSelectDate("2026-10-04")}>2026-10-04 선택</button>
    </div>
  ),
}));

beforeEach(() => localStorage.clear());

it("패턴을 꺼도 버튼의 숫자와 근거는 남는다. 다른 날짜와 주봉에는 없다", async () => {
  const user = userEvent.setup();
  render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByTitle(/데이터 범위:/);
  const labels = () => screen.getAllByRole("button", { name: /^(롱|숏)/ }).map((b) => b.textContent);
  const chart = () => screen.getByTestId("chart-patterns").textContent;

  expect([labels(), chart()]).toEqual([["롱 0", "숏 0 (1)"], "0"]);   // 처음에는 꺼져 있다
  await user.click(indicator("패턴"));
  expect([labels(), chart()]).toEqual([["롱 0", "숏 0 (1)"], "1"]);
  await user.click(indicator("패턴"));
  expect(chart()).toBe("0");
  await user.click(screen.getByRole("button", { name: /^숏/ }));
  expect(screen.getByRole("region", { name: "숏 근거" })).toHaveTextContent(text);

  await user.click(screen.getByRole("button", { name: "2026-10-04 선택" }));
  expect(labels()).toEqual(["롱 0", "숏 0"]);
  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect(screen.queryByText(/더블탑/)).toBeNull();
});
