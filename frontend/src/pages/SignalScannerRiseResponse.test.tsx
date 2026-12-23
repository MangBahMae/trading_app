import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getDashboard } from "../api/dashboard";
import { breakoutTitle, type BreakoutEvent, type BreakoutResponse } from "../api/breakoutRetest";
import { chartStructureTitle, type ChartStructureResponse, type StructureSignal } from "../api/chartStructure";
import { doubleTopTitle, type DoubleTopResponse, type DoubleTopSignal } from "../api/doubleTop";
import { tripleStructureTitle, type TripleSignal, type TripleStructureResponse } from "../api/tripleStructure";
import type { RiseResponse } from "../api/riseResponse";
import type { DashboardResponse } from "../types";
import SignalScanner from "./SignalScanner";
import { featureFlags } from "../featureFlags";

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate }: { onSelectDate: (day: string) => void }) =>
    <button onClick={() => onSelectDate("2022-01-05")}>5일 봉 선택</button>,
}));

const dashboard: DashboardResponse = {
  candles: ["2022-01-05", "2022-01-06"].map((date) => ({
    date, open: 110, high: 112, low: 108, close: 110, volume: 120,
    ema9: null, ema20: null, ema50: null, ema200: null, rsi: null,
  })),
  date_range: { min: "2022-01-05", max: "2022-01-06" },
  signals: { "2022-01-06": [{ text: "추세선 하향 이탈", direction: "short" }] },
  manual_lines: [], divergence_markers: [],
};

function result(date: string, fields: Partial<RiseResponse> = {}): RiseResponse {
  return {
    date, enabled: true, symbol: "BTCUSDT", interval: "1d", data_source: "synthetic_demo",
    market: "상승 추세 유지", long_exit: "기존 롱 종료 검토 · 상승 추세선 이탈", short_signal: "없음",
    events: [{
      id: "trend-3-break-1", date, kind: "trend_break", label: "추세선 이탈",
      evidence: ["당일 선 가격 111, 종가 110"],
    }],
    details: { market: { candle_shape: "도지", surge_sources: [], first_peak: 113 },
      drawings: { trendline_status: "우상향 추세선 확인", support_status: "수동 지지 미확인" } },
    ...fields,
  };
}

const fetchApi = vi.fn<typeof fetch>();
const toggleName = "상승·급등 대응 · 실험";
const dashboardApi = vi.mocked(getDashboard);
const panel = () => screen.getByRole("region", { name: toggleName });

async function load() {
  const user = userEvent.setup();
  render(<SignalScanner nav={null} />);
  await screen.findByRole("checkbox", { name: toggleName });
  return user;
}

// 숨겨 둔 실험 버튼의 동작은 플래그를 켜고 검사한다
beforeEach(() => { featureFlags.showExperimentButtons = true; });
afterEach(() => { featureFlags.showExperimentButtons = false; });

describe("선택한 일봉과 상승 대응 실험", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchApi.mockReset());
    dashboardApi.mockReset().mockImplementation(async () => ({ ...dashboard }));
    fetchApi.mockImplementation(async (url) => {
      const day = new URL(String(url), "http://localhost").searchParams.get("date")!;
      return Response.json(result(day));
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    { context: "신규 신호 없음", exit: "해당 없음", short: "해당 없음", caution: true },
    { context: "도형 조회 실패", exit: "해당 없음", short: "해당 없음", caution: false, warnings: ["도형 이력 확인 실패"] },
    { context: "롱 종료 검토", exit: "기존 롱 종료 검토 · 상승 추세선 이탈", short: "해당 없음", caution: false },
    { context: "숏 후보 발행", exit: "해당 없음", short: "숏 후보 · 지지 재시험 실패", caution: false },
  ])("같은 상승 추세에서 $context 여부에 따라 숏 진입 주의를 구분한다", async ({ exit, short, caution, warnings }) => {
    const market = "롱 우세 · 정배열 유지";
    fetchApi.mockResolvedValueOnce(Response.json(result("2022-01-06", {
      market, long_exit: exit, short_signal: short, events: [],
      details: { warnings, market: { ema_regime: "bullish", price_direction: "up", price_phase: "상승 추세 유지" } },
    })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await within(panel()).findByText(market);
    const label = within(panel()).queryByText("숏 진입 주의");
    if (caution) expect(label).toBeVisible();
    else expect(label).not.toBeInTheDocument();
    if (exit !== "해당 없음") expect(within(panel()).getByText(exit)).toBeVisible();
    if (short !== "해당 없음") expect(within(panel()).getByText(short)).toBeVisible();
  });

  it("기본 OFF에서 요청을 만들지 않고, 켜면 기존 롱·숏 집계와 독립된 세 판단을 표시한다", async () => {
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: toggleName });
    expect(toggle).not.toBeChecked();
    expect(fetchApi).not.toHaveBeenCalled();
    await user.click(toggle);
    await screen.findByText("상승 추세 유지");
    expect(fetchApi).toHaveBeenCalledTimes(1);
    expect(fetchApi).toHaveBeenCalledWith(`${import.meta.env.VITE_API_BASE_URL ?? ""}/api/rise-response?date=2022-01-06`,
      { signal: expect.any(AbortSignal) });
    expect([...panel().querySelectorAll("dd")].map((node) => node.textContent))
      .toEqual(["상승 추세 유지", "기존 롱 종료 검토 · 상승 추세선 이탈", "없음"]);
    expect(panel()).toHaveTextContent("합성 데이터 · 검증용");
    expect(screen.getByRole("checkbox", { name: "급락 대응 · 실험" })).not.toBeChecked();
    const count = screen.getByRole("button", { name: /^숏 \d+$/ });
    expect(count).toHaveTextContent("숏 1");
    await user.click(within(panel()).getByText("판정 근거와 당일 사건"));
    expect(within(panel()).getByText("캔들 모양 · 도지")).toBeVisible();
    expect(within(panel()).getByText("당일 선 가격 111, 종가 110")).toBeVisible();
    expect(within(panel()).getByText("우상향 추세선 확인 · 수동 지지 미확인")).toBeVisible();
  });

  it("서버가 확정한 구조의 두 날짜와 관찰·후보의 상태, 출처, 기간을 상세에 구분한다", async () => {
    const date = "2022-01-06";
    fetchApi.mockResolvedValueOnce(Response.json(result(date, {
      market: "역배열 속 반등", short_signal: "숏 관찰 · EMA50 거부",
      details: {
        market: {
          ema_regime: "bearish", ema50: 112.5, price_direction: "up",
          swing_highs: [{ date: "2022-01-03", confirmed_on: "2022-01-04", price: 112 }],
          active_watches: [{ id: "watch-2", date: "2022-01-02", watch_breakout: 113.12 }],
        },
        drawings: { levels: [{ kind: "resistance", version: "EMA50", source: "EMA50",
          price: 113, current_price: 112.5, state: "종가 거부 확인", touch_date: "2022-01-05" }] },
        lifecycle: [
          { id: "watch-1", label: "EMA50 거부", source: "EMA50", status: "new", started_on: date, age_days: 1 },
          { id: "watch-2", label: "고점 재시도 실패", source: "고점 재시도", status: "maintained",
            started_on: "2022-01-02", age_days: 5 },
          { id: "watch-3", label: "수동선 거부", source: "수동 저항", status: "released",
            started_on: "2022-01-01", ended_on: date, age_days: 6 },
          { id: "short-4", label: "지지 재시험 실패", source: "수동 지지", status: "invalidated",
            started_on: "2022-01-04", ended_on: date, age_days: 3 },
        ],
      },
    })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await screen.findByText("역배열 속 반등");
    await user.click(within(panel()).getByText("판정 근거와 당일 사건"));
    for (const text of ["EMA9·20·50 역배열", "가격 구조 · 고점·저점 상승", "EMA50 112.5",
      "고점 112 · 발생 2022-01-03 → 확인 2022-01-04", "고점 재시도 · 시작 2022-01-02 · 5일",
      "접촉 당시 EMA50 113", "당일 EMA50 112.5", "해제 기준 · 종가 113.12 초과",
      "수동 지지 · 시작 2022-01-04 · 종료 2022-01-06 · 3일"]) {
      expect(within(panel()).getByText(text)).toBeVisible();
    }
    const outcomes = panel().querySelector("dl")!;
    for (const badge of ["신규", "유지", "해제", "무효"]) {
      expect(within(outcomes).getByText(badge)).toBeVisible();
      expect(within(within(panel()).getByRole("list")).getByText(badge)).toBeVisible();
    }
  });

  it("이전 날짜의 늦은 응답을 취소하고 새 날짜의 API 문구를 표시한다", async () => {
    let finish!: (response: Response) => void;
    fetchApi.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    await screen.findByText("상승 추세 유지");
    expect(panel()).toHaveAttribute("data-date", "2022-01-05");
    expect(fetchApi.mock.calls[0][1]?.signal?.aborted).toBe(true);
    await act(async () => finish(Response.json(result("2022-01-06", { short_signal: "이전 날짜" }))));
    expect(screen.queryByText("이전 날짜")).not.toBeInTheDocument();
  });

  it("주봉 전환 때 결과를 숨기고 추가 요청을 만들지 않는다", async () => {
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await screen.findByText("상승 추세 유지");
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.getByRole("radio", { name: "1W" })).toBeChecked());
    expect(screen.queryByRole("checkbox", { name: toggleName })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: toggleName })).not.toBeInTheDocument();
    expect(fetchApi).toHaveBeenCalledTimes(1);
  });

  it("서버 OFF와 날짜 불일치를 신호 없음과 구분한다", async () => {
    fetchApi.mockResolvedValueOnce(Response.json(result("2022-01-06", { enabled: false })));
    fetchApi.mockResolvedValueOnce(Response.json(result("2022-01-06")));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await waitFor(() => expect(screen.queryByRole("region", { name: toggleName })).not.toBeInTheDocument());   // 꺼진 기능은 아무것도 안 보인다
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("선택한 BTCUSDT 일봉");
    expect(panel().querySelector("dl")).toBeNull();
  });
});

function breakoutEvent(date: string, fields: Partial<BreakoutEvent> = {}): BreakoutEvent {
  return {
    id: "try-1-long", type: "long_candidate", label: "롱 후보 · 돌파 가격 지지 확인", origin: "breakout_retest",
    status: "new", drawing_id: "지지선 1", version_id: "첫 버전", drawing_kind: "trend",
    attempt_id: "try-1", breakout_date: "2022-01-03", retest_date: date, confirmed_date: date,
    bottom: 100, top: 100, close: 101, candle_shape: "도지", volume: 123, linked_ids: ["try-1-break"],
    evidence: [], steps: [
      { id: "try-1-break", type: "breakout_up", label: "상향 돌파", date: "2022-01-03", bottom: 102, top: 102, close: 103 },
      { id: "try-1-long", type: "long_candidate", label: "지지 확인", date, bottom: 100, top: 100, close: 101 },
    ], ...fields,
  };
}

function breakoutResult(date: string, fields: Partial<BreakoutResponse> = {}): BreakoutResponse {
  return {
    date, enabled: true, symbol: "BTCUSDT", interval: "1d", market_label: "롱 우세 · 정배열 유지",
    market_context: null, data_source: "synthetic_demo", history_status: "recorded",
    remaining_long_exits: [], warnings: [], events: [], active: [], ...fields,
  };
}

function doubleTopResult(date: string, updates: Partial<DoubleTopSignal> = {}): DoubleTopResponse {
  const signal: DoubleTopSignal = {
    id: "top-watch", structure_id: "top-1", kind: "high_retry", label: "숏 관찰 · 첫 고점 재시도",
    occurred_on: date, close: 109, reference_price: 110, valid_through: null,
    first_high: { date: "2021-12-29", price: 110, confirmed_on: "2021-12-31" },
    neckline: { date: "2022-01-02", price: 100 }, retry_high: { date: "2022-01-05", price: 109 },
    after_surge: true, peak_failure: null, breakdown_on: null, retest_on: null, long_exit: null,
    invalidation: { price: 111.1, comparison: "gt" }, previous_id: null, linked_event_id: null,
    publication: "independent", status: "new", ...updates,
  };
  return {
    enabled: true, date, interval: "1d", symbol: "BTCUSDT", data_source: "synthetic_demo", signal,
    events: signal.publication === "independent" ? [signal] : [], warnings: [],
    context: { market: "롱 우세 · 정배열 유지", price_phase: "상승 추세 유지", ema_regime: "bullish", price_direction: "up",
      surge_context: true, surge_sources: ["장대양봉"], drop_phase: "normal", accelerating: false,
      candle_shape: "도지", volume_ratio: 2.3, volume_bars: 3 },
  };
}

describe("일봉의 고점 재시도와 더블탑", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchApi.mockReset());
    dashboardApi.mockReset().mockImplementation(async () => ({ ...dashboard }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("토글과 선택일을 따라 관찰, 구조 확인, 기존 롱 주의를 구분하고 주봉에서는 조회를 멈춘다", async () => {
    fetchApi.mockImplementation(async (url) => {
      const day = new URL(String(url), "http://localhost").searchParams.get("date")!;
      return Response.json(doubleTopResult(day, day === "2022-01-06" ? {
        kind: "double_top_confirmed", label: "더블탑 구조 확인 · 넥라인 종가 이탈", breakdown_on: day,
        long_exit: { id: "top-exit", label: "기존 롱 종료 주의 · 넥라인 이탈", occurred_on: day, linked_event_id: null },
      } : {}));
    });
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: doubleTopTitle });
    expect(toggle).not.toBeChecked();
    expect(fetchApi).not.toHaveBeenCalled();
    await user.click(toggle);
    const region = within(screen.getByRole("region", { name: doubleTopTitle }));
    await region.findByText("더블탑 구조 확인 · 넥라인 종가 이탈");
    expect(region.getByText("기존 롱 종료 주의 · 넥라인 이탈")).toBeVisible();
    expect(region.queryByText(/숏 후보/)).toBeNull();
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    await region.findByText("숏 관찰 · 첫 고점 재시도");
    expect(region.getByText(/넥라인 100 종가 이탈 전 · 상승 추세 유지/)).toBeVisible();
    expect(region.queryByText(/기존 롱 종료 주의/)).toBeNull();
    await user.click(region.getByText("구조와 선택일 근거"));
    expect(region.getByText("급등 근거 · 장대양봉")).toBeVisible();
    expect(region.getByText("가격 구조 · 고점·저점 상승")).toBeVisible();
    expect(region.getByText(/거래량 · 직전 3봉 평균 대비 2.3배/)).toBeVisible();
    expect(fetchApi.mock.calls.map(([url]) => new URL(String(url), "http://localhost").pathname))
      .toEqual(["/api/double-top", "/api/double-top"]);
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: doubleTopTitle })).toBeNull());
    expect(screen.queryByRole("region", { name: doubleTopTitle })).toBeNull();
    expect(fetchApi).toHaveBeenCalledTimes(2);
  });

  it("연결된 숏 후보를 한 패널에서만 보여주고 기존 상승 대응의 숏 근거 없음 안내를 조정한다", async () => {
    const day = "2022-01-06";
    const candidate = breakoutEvent(day, { id: "short-1", type: "short_candidate", label: "숏 후보 · 지지 재시험 실패" });
    fetchApi.mockImplementation(async (url) => {
      if (String(url).includes("/breakout-retest")) return Response.json(breakoutResult(day, { active: [candidate] }));
      if (String(url).includes("/rise-response")) return Response.json(result(day, {
        market: "롱 우세 · 정배열 유지", short_signal: "해당 없음", long_exit: "해당 없음",
      }));
      return Response.json(doubleTopResult(day, { kind: "neckline_retest_short", label: "숏 후보 · 넥라인 재시험 저항",
        linked_event_id: candidate.id, publication: "linked" }));
    });
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await within(panel()).findByText("숏 진입 주의");
    await user.click(screen.getByRole("checkbox", { name: doubleTopTitle }));
    const region = within(screen.getByRole("region", { name: doubleTopTitle }));
    await region.findByText("숏 후보 · 넥라인 재시험 저항");
    expect(region.getByText("연결")).toBeVisible();
    expect(within(panel()).queryByText("숏 진입 주의")).toBeNull();
    const breakout = screen.getByRole("checkbox", { name: breakoutTitle });
    await user.click(breakout);
    await region.findByText("같은 판단은 돌파·재시험 패널에 표시했습니다.");
    expect(region.queryByText("숏 후보 · 넥라인 재시험 저항")).toBeNull();
    await user.click(breakout);
    expect(await region.findByText("숏 후보 · 넥라인 재시험 저항")).toBeVisible();
  });

  it("서버 OFF, 이력 조회 보류, 잘못된 선택일을 구분한다", async () => {
    const current = "2022-01-06";
    fetchApi.mockResolvedValueOnce(Response.json({ ...doubleTopResult(current), enabled: false }));
    fetchApi.mockResolvedValueOnce(Response.json(doubleTopResult("2022-01-05", {
      kind: "neckline_retest_short", label: "숏 후보 · 넥라인 재시험 저항", publication: "pending",
    })));
    fetchApi.mockResolvedValueOnce(Response.json(doubleTopResult(current)));
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: doubleTopTitle });
    await user.click(toggle);
    await waitFor(() => expect(screen.queryByRole("region", { name: doubleTopTitle })).not.toBeInTheDocument());   // 꺼진 기능은 아무것도 안 보인다
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    await screen.findByText("숏 후보 연결 확인 보류");
    expect(screen.queryByText("숏 후보 · 넥라인 재시험 저항")).toBeNull();
    await user.click(toggle);
    await user.click(toggle);
    expect(await screen.findByRole("alert")).toHaveTextContent("선택한 BTCUSDT 일봉과 고점 구조");
  });
});

function structureResult(date: string, updates: Partial<StructureSignal> = {}): ChartStructureResponse {
  const signal: StructureSignal = {
    id: "structure-watch", structure_id: "bottom-1", kind: "low_retry", label: "롱 관찰 · 첫 저점 방어",
    occurred_on: date, close: 102, reference_price: 100, invalid_below: 100, valid_through: null,
    first_low: { date: "2021-12-30", price: 100, confirmed_on: "2022-01-01" },
    neckline: { date: "2022-01-03", price: 110 }, retry_low: { date: "2022-01-05", price: 100.5 },
    after_drop: true, breakout_on: null, previous_id: null, linked_event_id: null,
    publication: "independent", status: "new", ...updates,
  };
  return {
    date, enabled: true, symbol: "BTCUSDT", interval: "1d", data_source: "synthetic_demo",
    signal, events: signal.publication === "independent" ? [signal] : [], warnings: [],
    context: { market: "하락 우세 · 역배열", ema_regime: "bearish", price_direction: "down",
      drop_phase: "post_drop", accelerating: false, candle_shape: "망치형", volume_ratio: 2.4, volume_bars: 3 },
  };
}

function tripleSignal(date: string, pattern: TripleSignal["pattern"], updates: Partial<TripleSignal> = {}): TripleSignal {
  const bottom = pattern === "triple_bottom";
  const testPrice = bottom ? 100 : 110;
  const first = { date: "2021-12-10", price: testPrice, confirmed_on: "2021-12-12" };
  const neck = { date: "2021-12-29", price: bottom ? 110 : 100 };
  return {
    id: `${pattern}-event`, structure_id: pattern, kind: "watch", pattern, occurred_on: date,
    label: bottom ? "롱 관찰 · 트리플바텀 가능성" : "숏 관찰 · 트리플탑 가능성", close: testPrice, reference_price: testPrice,
    valid_through: null, neckline: neck, previous_id: null, linked_event_id: null, publication: "independent", status: "new",
    tests: [first, { date: "2021-12-24", price: testPrice }, { date, price: testPrice }],
    turns: [{ date: "2021-12-17", price: bottom ? 107 : 103 }, neck], related_event_ids: [],
    after_drop: bottom, after_surge: !bottom, breakout_on: null, retest_on: null, long_exit: null,
    invalidation: { price: testPrice, comparison: bottom ? "lt" : "gt" }, ...updates,
  };
}

function tripleResult(date: string, signals: TripleSignal[]): TripleStructureResponse {
  return {
    enabled: true, date, interval: "1d", symbol: "BTCUSDT", data_source: "synthetic_demo", signals,
    events: signals.filter((s) => s.publication === "independent" && s.status === "new"), warnings: [],
    context: { ...doubleTopResult(date).context!, slope_recent: .0025, slope_previous: -.001, slope_bars: 3 },
  };
}

describe("세 번 시험한 일봉 차트 구조", () => {
  const day = "2022-01-06";
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchApi.mockReset());
    dashboardApi.mockReset().mockImplementation(async () => ({ ...dashboard }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("일봉 토글 하나에서 양방향 구조와 날짜별 판정·가격·기울기를 표시한다", async () => {
    const exit = { id: "triple-exit", label: "기존 롱 종료 주의 · 넥라인 이탈", linked_event_id: null, occurred_on: day };
    fetchApi.mockImplementation(async (url) => {
      const selected = new URL(String(url), "http://localhost").searchParams.get("date")!;
      const bottom = tripleSignal(selected, "triple_bottom");
      const top = tripleSignal(selected, "triple_top", { kind: "confirmed", label: "트리플탑 구조 확인 · 넥라인 종가 이탈",
        breakout_on: selected, long_exit: exit });
      return Response.json(tripleResult(selected, selected === day ? [bottom, top] : []));
    });
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: tripleStructureTitle });
    expect(toggle).not.toBeChecked();
    expect(fetchApi).not.toHaveBeenCalled();
    await user.click(toggle);
    const region = within(screen.getByRole("region", { name: tripleStructureTitle }));
    expect(await region.findByText("롱 관찰 · 트리플바텀 가능성")).toBeVisible();
    expect(region.getByText("트리플탑 구조 확인 · 넥라인 종가 이탈")).toBeVisible();
    expect(region.getByText(exit.label)).toBeVisible();
    expect(region.queryByText(/숏 후보/)).toBeNull();
    await user.click(region.getByText("트리플바텀 가격과 발생일"));
    expect(region.getByText("첫 번째 저점 100 · 2021-12-10 발생 · 2021-12-12 확인")).toBeVisible();
    expect(region.getByText("두 번째 반등 고점 110 · 2021-12-29")).toBeVisible();
    expect(region.getByText("기준 넥라인 110 · 2021-12-29")).toBeVisible();
    await user.click(region.getByText("선택일 시장 근거"));
    expect(region.getByText("종가 로그 기울기 · 최근 3봉 +0.25%/봉 · 직전 3봉 -0.1%/봉")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    await region.findByText("선택일에 추적 중인 트리플 구조가 없습니다.");
    expect(region.queryByText(exit.label)).toBeNull();
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: tripleStructureTitle })).toBeNull());
    expect(fetchApi.mock.calls.map(([url]) => new URL(String(url), "http://localhost").pathname))
      .toEqual(["/api/triple-structure", "/api/triple-structure"]);
  });

  it("같은 재시험 후보는 실제로 열린 돌파·더블 패널 한 곳에만 강조한다", async () => {
    const original = breakoutEvent(day);
    const bottom = structureResult(day, { kind: "neckline_retest", label: "롱 후보 · 넥라인 재시험 지지",
      publication: "linked", linked_event_id: original.id });
    const triple = tripleSignal(day, "triple_bottom", { kind: "candidate", label: "롱 후보 · 트리플바텀 넥라인 재시험",
      publication: "linked", linked_event_id: original.id, related_event_ids: [bottom.signal!.id] });
    fetchApi.mockImplementation(async (url) => {
      if (String(url).includes("/breakout-retest")) return Response.json(breakoutResult(day, { active: [original] }));
      if (String(url).includes("/chart-structure")) return Response.json(bottom);
      return Response.json(tripleResult(day, [triple]));
    });
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: tripleStructureTitle }));
    const region = within(screen.getByRole("region", { name: tripleStructureTitle }));
    expect(await region.findByText(triple.label)).toBeVisible();
    const doubleToggle = screen.getByRole("checkbox", { name: chartStructureTitle });
    await user.click(doubleToggle);
    await region.findByText("트리플바텀 롱 후보 · 같은 판단은 더블바텀 패널에 표시했습니다.");
    expect(region.queryByText(triple.label)).toBeNull();
    expect(region.queryByText("신규")).toBeNull();
    const breakout = screen.getByRole("checkbox", { name: breakoutTitle });
    await user.click(breakout);
    await region.findByText("트리플바텀 롱 후보 · 같은 판단은 돌파·재시험 패널에 표시했습니다.");
    expect(within(screen.getByRole("region", { name: chartStructureTitle })).queryByText(bottom.signal!.label)).toBeNull();
    await user.click(doubleToggle);
    await user.click(breakout);
    expect(await region.findByText(triple.label)).toBeVisible();
  });

  it("같은 구조 확인은 단계를 남기고, 과거 더블 사건에 연결된 세 번째 시험은 독립 관찰로 표시한다", async () => {
    fetchApi.mockImplementation(async (url) => {
      const selected = new URL(String(url), "http://localhost").searchParams.get("date")!;
      const top = doubleTopResult(selected, selected === day ? {
        id: "double-top-confirmed", kind: "double_top_confirmed", label: "더블탑 구조 확인 · 넥라인 종가 이탈",
      } : {});
      if (String(url).includes("/double-top")) return Response.json(top);
      const triple = tripleSignal(selected, "triple_top", selected === day ? {
        kind: "confirmed", label: "트리플탑 구조 확인 · 넥라인 종가 이탈",
        publication: "linked", linked_event_id: top.signal!.id,
      } : { related_event_ids: [top.signal!.id] });
      return Response.json(tripleResult(selected, [triple]));
    });
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: doubleTopTitle }));
    await user.click(screen.getByRole("checkbox", { name: tripleStructureTitle }));
    const region = within(screen.getByRole("region", { name: tripleStructureTitle }));
    await region.findByText("트리플탑 구조 확인 · 같은 판단은 더블탑 패널에 표시했습니다.");
    expect(region.queryByText("신규")).toBeNull();
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    expect(await region.findByText("숏 관찰 · 트리플탑 가능성")).toBeVisible();
    await user.click(region.getByText("트리플탑 가격과 발생일"));
    expect(region.getByText("관련 사건 top-watch")).toBeVisible();
  });

  it("서버 OFF·후보 연결 보류·잘못된 날짜 응답을 서로 구분한다", async () => {
    const pending = tripleSignal(day, "triple_top", { label: "숏 후보 · 트리플탑 넥라인 재시험", kind: "candidate", publication: "pending" });
    fetchApi.mockResolvedValueOnce(Response.json({ ...tripleResult(day, []), enabled: false }));
    fetchApi.mockResolvedValueOnce(Response.json(tripleResult(day, [pending])));
    fetchApi.mockResolvedValueOnce(Response.json(tripleResult(day, [{ ...pending, kind: "expired", status: "ended", label: "트리플탑 숏 후보 표시 만료" }])));
    fetchApi.mockResolvedValueOnce(Response.json(tripleResult(day, [pending])));
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: tripleStructureTitle });
    await user.click(toggle);
    await waitFor(() => expect(screen.queryByRole("region", { name: tripleStructureTitle })).not.toBeInTheDocument());   // 꺼진 기능은 아무것도 안 보인다
    await user.click(toggle);
    await user.click(toggle);
    await screen.findByText("트리플탑 후보 연결 확인 보류");
    expect(screen.queryByText(pending.label)).toBeNull();
    await user.click(toggle);
    await user.click(toggle);
    await screen.findByText("트리플탑 숏 후보 표시 만료");
    expect(screen.getByText("연결 확인 보류")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("선택한 BTCUSDT 일봉과 트리플 구조");
  });
});

describe("일봉의 저점 재시도와 더블바텀", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchApi.mockReset());
    dashboardApi.mockReset().mockImplementation(async () => ({ ...dashboard }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("기본 OFF이며 선택한 일봉에 관찰과 구조 확인을 따로 표시한다", async () => {
    fetchApi.mockImplementation(async (url) => {
      const day = new URL(String(url), "http://localhost").searchParams.get("date")!;
      return Response.json(structureResult(day, day === "2022-01-06" ? {
        kind: "double_bottom_confirmed", label: "더블바텀 구조 확인 · 넥라인 종가 돌파",
        id: "structure-confirmed", previous_id: "structure-watch", breakout_on: day, close: 112, invalid_below: 110,
      } : {}));
    });
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: chartStructureTitle });
    expect(toggle).not.toBeChecked();
    expect(fetchApi).not.toHaveBeenCalled();
    await user.click(toggle);
    const region = screen.getByRole("region", { name: chartStructureTitle });
    await within(region).findByText("더블바텀 구조 확인 · 넥라인 종가 돌파");
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    await within(region).findByText("롱 관찰 · 첫 저점 방어");
    expect(region).toHaveTextContent("넥라인 110 종가 돌파 전 · 하락 추세 주의");
    expect(region).not.toHaveTextContent("더블바텀 구조 확인");
    await user.click(within(region).getByText("구조와 선택일 근거"));
    expect(within(region).getByText("첫 저점 100 · 2021-12-30 발생 · 2022-01-01 확인")).toBeVisible();
    expect(within(region).getByText("거래량 · 직전 3봉 평균 대비 2.4배")).toBeVisible();
    expect(within(region).getByText("캔들 모양 · 망치형")).toBeVisible();
    expect(within(region).getByText("EMA9·20·50 역배열 · 급락 후 관찰")).toBeVisible();
    expect(fetchApi.mock.calls.map(([url]) => new URL(String(url), "http://localhost").search))
      .toEqual(["?date=2022-01-06", "?date=2022-01-05"]);
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: chartStructureTitle })).toBeNull());
    expect(screen.queryByRole("region", { name: chartStructureTitle })).toBeNull();
    expect(fetchApi).toHaveBeenCalledTimes(2);
  });

  it("같은 넥라인 후보는 두 패널에서 한 번만 강조하고 돌파 패널을 닫으면 연결된 후보를 보여준다", async () => {
    const day = "2022-01-06";
    const canonical = breakoutEvent(day);
    fetchApi.mockImplementation(async (url) => Response.json(String(url).includes("/breakout-retest")
      ? breakoutResult(day, { events: [canonical] })
      : structureResult(day, { kind: "neckline_retest", label: "롱 후보 · 넥라인 재시험 지지",
          linked_event_id: canonical.id, publication: "linked" })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: chartStructureTitle }));
    const region = within(screen.getByRole("region", { name: chartStructureTitle }));
    await region.findByText("롱 후보 · 넥라인 재시험 지지");
    const breakout = screen.getByRole("checkbox", { name: breakoutTitle });
    await user.click(breakout);
    await region.findByText("같은 넥라인 판단은 돌파·재시험 패널에 표시했습니다.");
    expect(region.queryByText("롱 후보 · 넥라인 재시험 지지")).toBeNull();
    expect(within(screen.getByRole("list", { name: "선택일 돌파·재시험" })).getByText(canonical.label)).toBeVisible();
    await user.click(breakout);
    expect(await region.findByText("롱 후보 · 넥라인 재시험 지지")).toBeVisible();
  });

  it("서버 OFF와 잘못된 날짜 응답을 구분한다", async () => {
    fetchApi.mockResolvedValueOnce(Response.json({ ...structureResult("2022-01-06"), enabled: false }));
    fetchApi.mockResolvedValueOnce(Response.json(structureResult("2022-01-06")));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: chartStructureTitle }));
    await waitFor(() => expect(screen.queryByRole("region", { name: chartStructureTitle })).not.toBeInTheDocument());   // 꺼진 기능은 아무것도 안 보인다
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("선택한 BTCUSDT 일봉");
  });

  it("기존 상승 대응이 같은 첫 저점 이탈을 발행하면 구조 실패에 연결한다", async () => {
    const day = "2022-01-06";
    const id = "rise:swing-low:support_break";
    fetchApi.mockImplementation(async (url) => Response.json(String(url).includes("/rise-response")
      ? result(day, { long_exit: "확정 스윙 저점 100 이탈", events: [{ id, date: day, kind: "support_break", label: "지지 이탈" }] })
      : structureResult(day, { kind: "low_broken", label: "구조 실패 · 첫 저점 종가 이탈",
          linked_event_id: id, publication: "linked", status: "ended" })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await user.click(screen.getByRole("checkbox", { name: chartStructureTitle }));
    await screen.findByText("구조 실패 · 같은 저점 이탈은 상승 대응 패널에 표시했습니다.");
    expect(within(panel()).getByText("확정 스윙 저점 100 이탈")).toBeVisible();
    expect(screen.queryByText("구조 실패 · 첫 저점 종가 이탈")).toBeNull();
  });
});

describe("일봉 돌파·재시험 실험", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchApi.mockReset());
    dashboardApi.mockReset().mockImplementation(async () => ({ ...dashboard }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("일봉 토글로만 요청하고 선택일 신규·유지와 각 날짜의 추세선 가격을 구분한다", async () => {
    fetchApi.mockImplementation(async (url) => {
      const day = new URL(String(url), "http://localhost").searchParams.get("date")!;
      const event = breakoutEvent("2022-01-05");
      return Response.json(breakoutResult(day, day === "2022-01-05"
        ? { events: [event], active: [event] } : { active: [{ ...event, status: "maintained" }] }));
    });
    const user = await load();
    const toggle = screen.getByRole("checkbox", { name: breakoutTitle });
    expect(toggle).not.toBeChecked();
    expect(fetchApi).not.toHaveBeenCalled();
    await user.click(toggle);
    const b = within(screen.getByRole("region", { name: breakoutTitle }));
    await b.findByText("유지");
    await user.click(screen.getByRole("button", { name: "5일 봉 선택" }));
    await b.findByText("신규");
    expect(b.getByRole("list", { name: "선택일 돌파·재시험" }).children).toHaveLength(1);
    await user.click(b.getByText("도형·가격과 사건 순서"));
    expect(b.getByText("선 가격 102")).toBeVisible();
    expect(b.getByText("선 가격 100")).toBeVisible();
    expect(b.getByText("합성 데이터 · 검증용")).toBeVisible();
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: breakoutTitle })).toBeNull());
    expect(fetchApi).toHaveBeenCalledTimes(2);
  });

  it("공유 사건 ID가 같을 때 신규 숏은 한 곳에서만 강조하고 별개 숏 관찰은 보존한다", async () => {
    const day = "2022-01-06";
    const label = "숏 후보 · 지지 재시험 실패";
    const event = breakoutEvent(day, { id: "legacy-short", type: "short_candidate", label, origin: "rise_response" });
    const watch = "숏 관찰 · 고점 재시도 실패";
    fetchApi.mockImplementation(async (url) => Response.json(String(url).includes("/breakout-retest")
      ? breakoutResult(day, { events: [event] })
      : result(day, { long_exit: "해당 없음", short_signal: label + " / " + watch,
          details: { lifecycle: [
            { id: event.id, label, source: "수동 지지", status: "new", started_on: day, age_days: 1 },
            { id: "watch", label: watch, source: "고점 재시도", status: "new", started_on: day, age_days: 1 },
          ] } })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await user.click(screen.getByRole("checkbox", { name: breakoutTitle }));
    const lines = await screen.findByRole("list", { name: "선택일 돌파·재시험" });
    expect(within(lines).getByText(label)).toBeVisible();
    expect(panel().querySelector("dl")).toHaveTextContent(watch);
    expect(panel().querySelector("dl")).not.toHaveTextContent(label);
    expect(screen.queryByText("숏 진입 주의")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^숏 \d+$/ })).toHaveTextContent("숏 1");
  });

  it("돌파 실패 관찰일에 다른 패널의 숏 진입 주의가 충돌하지 않는다", async () => {
    const day = "2022-01-06";
    fetchApi.mockImplementation(async (url) => Response.json(String(url).includes("/breakout-retest")
      ? breakoutResult(day, { events: [breakoutEvent(day, { type: "breakout_failed", label: "상향 돌파 실패 관찰" })] })
      : result(day, { market: "롱 우세 · 정배열 유지", long_exit: "해당 없음", short_signal: "해당 없음" })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await screen.findByText("숏 진입 주의");
    await user.click(screen.getByRole("checkbox", { name: breakoutTitle }));
    await screen.findByRole("list", { name: "선택일 돌파·재시험" });
    expect(screen.queryByText("숏 진입 주의")).not.toBeInTheDocument();
    expect(panel().querySelector("dl")).toHaveTextContent("숏 관찰·후보해당 없음");
  });

  it("같은 날 수동선 종료와 원본 후보 무효만 연결하고, 별개 스윙 저점 이탈은 상승 패널에 남긴다", async () => {
    const day = "2022-01-06";
    const manual = "기존 롱 종료 검토 · 수동 지지 100.00 이탈";
    const swing = "기존 롱 종료 검토 · 확정 스윙 저점 101.00 이탈";
    const ended = "숏 후보 무효 · 지지 회복";
    fetchApi.mockImplementation(async (url) => Response.json(String(url).includes("/breakout-retest")
      ? breakoutResult(day, { remaining_long_exits: [swing], events: [
          breakoutEvent(day, { id: "manual-break", type: "long_exit", label: manual, origin: "rise_response" }),
          breakoutEvent(day, { id: "recovered", type: "invalidated", label: ended, origin: "rise_response", status: "ended" }),
        ] })
      : result(day, { long_exit: manual + " / " + swing, short_signal: ended,
          events: [{ id: "recovered", kind: "support_reclaimed", date: day, label: ended, related: "old-short" }],
          details: { lifecycle: [{ id: "old-short", source: "수동 지지", label: "숏 후보 · 지지 재시험 실패",
            status: "invalidated", started_on: day, age_days: 1, reason: ended }] } })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await user.click(screen.getByRole("checkbox", { name: breakoutTitle }));
    await screen.findByRole("list", { name: "선택일 돌파·재시험" });
    const outcomes = panel().querySelector("dl")!;
    expect(outcomes).toHaveTextContent(swing);
    expect(outcomes).not.toHaveTextContent(manual);
    expect(outcomes).not.toHaveTextContent(ended);
    expect(outcomes).toHaveTextContent("위 돌파·재시험에 표시");
  });

  it("돌파 조회가 실패해도 기존 상승 패널의 숏 진입 주의는 유지한다", async () => {
    const day = "2022-01-06";
    fetchApi.mockImplementation(async (url) => String(url).includes("/breakout-retest") ? new Response(null, { status: 503 })
      : Response.json(result(day, { market: "롱 우세 · 정배열 유지", long_exit: "해당 없음", short_signal: "해당 없음" })));
    const user = await load();
    await user.click(screen.getByRole("checkbox", { name: toggleName }));
    await user.click(screen.getByRole("checkbox", { name: breakoutTitle }));
    await screen.findByRole("alert");
    expect(within(panel()).getByText("숏 진입 주의")).toBeVisible();
  });
});
