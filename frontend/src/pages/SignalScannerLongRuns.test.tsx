// 롱 진행선: 진행 중인 것은 항상, 끝난 것은 "지난 롱 진행 기록"을 켰을 때만. 저장, 1W, 서버에서 끈 경우, 개수와 섞이지 않는 것을 합성 응답으로 검사한다.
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
const PAST = "지난 롱 진행 기록";

it("처음에는 진행 중인 것만 보이고, 켠 것은 새로고침해도 유지된다. 진행 중인 것에만 글자가 붙고 개수는 그대로다", async () => {
  const user = userEvent.setup();
  const { unmount } = await show();
  const label = "롱 진행 중 · 2일째 · +10.0% · 남은 2/3";
  expect(runs.map((run) => run.label)).toEqual([label]);
  expect(sideCounts()).toEqual(["롱 신호 0개", "숏 신호 0개"]);
  expect(indicator(PAST)).not.toBeChecked();
  await user.click(indicator(PAST));
  expect(runs.map((run) => run.label)).toEqual([undefined, label]);
  unmount();
  await show();
  expect(indicator(PAST)).toBeChecked();
  expect(runs).toHaveLength(2);
  await user.click(indicator(PAST));
  expect(runs).toHaveLength(1);
});

it("1W와 서버에서 끈 경우(null)에는 선도 항목도 없다", async () => {
  const user = userEvent.setup();
  const { unmount } = await show();
  await user.click(screen.getByRole("radio", { name: "1W" }));
  await screen.findByText("BTCUSDT · 1W");
  expect(runs).toEqual([]);
  expect(queryIndicator(PAST)).toBeNull();
  unmount();
  served = null;
  await show();
  expect(runs).toEqual([]);
  expect(queryIndicator(PAST)).toBeNull();
});
