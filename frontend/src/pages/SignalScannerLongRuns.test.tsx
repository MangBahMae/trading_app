// 롱 진행선: 인디케이터 메뉴의 "롱 진행선"으로 지난 것과 진행 중인 것을 함께 켜고 끈다. 저장, 1W, 서버에서 끈 경우, 개수와 섞이지 않는 것을 합성 응답으로 검사한다.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { sideCounts } from "../test-fixtures/dailyPanel";
import { indicator, queryIndicator } from "../test-fixtures/indicators";
import SignalScanner from "./SignalScanner";
import type { ChartLongRun } from "../components/chart/longRun";
import type { DashboardResponse, LongRun, Timeframe } from "../types";

const done: LongRun = { start: "2026-10-01", sells: ["2026-10-02", "2026-10-03", "2026-10-04"], end: "2026-10-04", status: "done" };
const open: LongRun = { start: "2026-10-05", sells: ["2026-10-06"], end: "2026-10-06", status: "open" };
let served: LongRun[] | null;

function response(timeframe: Timeframe): DashboardResponse {
  const dates = Array.from({ length: 6 }, (_, i) => `2026-10-0${i + 1}`);
  return {
    candles: dates.map((date, i) => ({ date, open: 100, high: 120, low: 90, close: i === 5 ? 110 : 100, volume: 300,
      ema9: null, ema20: null, ema50: null, ema200: null, rsi: null })),
    date_range: { min: dates[0], max: dates[5] }, signals: {}, manual_lines: [], divergence_markers: [],
    ...(timeframe === "1D" && { long_runs: served }),
  };
}

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn(async (_refresh: boolean, timeframe: Timeframe) => response(timeframe)),
  addHorizontalLine: vi.fn(), addTrendLine: vi.fn(), addZone: vi.fn(), deleteLine: vi.fn(), updateTrend: vi.fn(), updateZone: vi.fn(),
  saveZoneSuggestion: vi.fn(), dismissZoneSuggestion: vi.fn() }));
let runs: ChartLongRun[];
vi.mock("../components/chart/TvChart", () => ({ default: (props: { longRuns: ChartLongRun[] }) => { runs = props.longRuns; return <div />; } }));

beforeEach(() => {
  localStorage.clear();
  served = [done, open];
});

async function show() {
  const view = render(<SignalScanner nav={<span>테스트</span>} />);
  await screen.findByTitle(/데이터 범위:/);
  return view;
}
const NAME = "롱 진행선";

it("처음에는 켜져 있어 지난 것과 진행 중인 것이 모두 나온다. 글자는 진행 중인 것에만 붙고 롱/숏 개수는 그대로다", async () => {
  await show();
  expect(indicator(NAME)).toBeChecked();
  expect(runs).toEqual([{ ...done, label: undefined }, { ...open, label: "롱 진행 중 · 2일째 · +10.0% · 남은 2/3" }]);
  expect(sideCounts()).toEqual(["롱 신호 0개", "숏 신호 0개"]);
});

it("끄면 진행 중인 것까지 모두 사라지고, 켜고 끈 것은 새로고침해도 유지된다", async () => {
  const user = userEvent.setup();
  let { unmount } = await show();
  await user.click(indicator(NAME));
  expect(runs).toEqual([]);
  expect(localStorage.getItem("ccx.showLongRuns")).toBe("off");
  unmount();
  ({ unmount } = await show());
  expect(indicator(NAME)).not.toBeChecked();
  expect(runs).toEqual([]);
  await user.click(indicator(NAME));
  expect(runs).toHaveLength(2);
  unmount();
  await show();
  expect(indicator(NAME)).toBeChecked();
  expect(runs).toHaveLength(2);
});

it("1W와 서버에서 끈 경우(null)에는 선도 항목도 없다", async () => {
  const user = userEvent.setup();
  const { unmount } = await show();
  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect(runs).toEqual([]);
  expect(queryIndicator(NAME)).toBeNull();
  unmount();
  served = null;
  await show();
  expect(runs).toEqual([]);
  expect(queryIndicator(NAME)).toBeNull();
});
