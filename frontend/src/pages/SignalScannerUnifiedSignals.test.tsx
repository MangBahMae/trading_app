import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getDashboard } from "../api/dashboard";
import { unifiedSignalsTitle, type DailyBullishEngulfing, type EngulfingReaction, type EventGuidance,
  type UnifiedEvent, type UnifiedSignalsResponse } from "../api/unifiedSignals";
import UnifiedSignalsPanel from "../components/UnifiedSignalsPanel";
import type { StructureOverlay, StructureSnapshot } from "../components/chart/structureOverlay";
import type { DashboardResponse } from "../types";
import SignalScanner from "./SignalScanner";
import { featureFlags } from "../featureFlags";

vi.mock("../api/dashboard", () => ({ getDashboard: vi.fn() }));
vi.mock("../components/chart/TvChart", () => ({
  default: ({ onSelectDate, structureOverlay, showStructureNeckline }: {
    onSelectDate: (day: string) => void; structureOverlay?: StructureSnapshot | null; showStructureNeckline?: boolean;
  }) => <button onClick={() => onSelectDate("2022-01-05")} data-chart-event={structureOverlay?.item.event_id}
    data-neckline={showStructureNeckline}>이전 일봉 선택</button>,
}));

const day = "2022-01-06";
const dashboard: DashboardResponse = {
  candles: ["2022-01-05", day].map((date) => ({
    date, open: 110, high: 112, low: 108, close: 110, volume: 120,
    ema9: null, ema20: null, ema50: null, ema200: null, rsi: null,
  })),
  date_range: { min: "2022-01-05", max: day }, signals: {}, manual_lines: [], divergence_markers: [],
};
const candidate: UnifiedEvent = {
  id: "shared-retest", source_ids: ["breakout-1", "triple-1"], related_ids: ["neckline-1"],
  sources: ["breakout", "triple_bottom"], stage: "long_candidate", direction: "long",
  label: "넥라인 지지 재시험 확인", status: "new", occurred_on: day, reference_price: 108,
  retest_on: "2022-01-05", invalidation: "종가 108 미만", valid_through: "2022-01-14",
  evidence: ["저가 107.9에서 지지 회복", "재시험일 2022-01-05"],
};
const candidateShape: StructureOverlay = {
  event_id: candidate.id, source_event_id: "triple-1", structure_id: "triple", pattern: "triple_bottom",
  direction: "long", stage: "candidate", active: true, representative: true, occurred_on: day,
  body: [{ date: "2022-01-05", price: 108 }, { date: day, price: 109 }],
  neckline: { date: "2022-01-05", price: 110 }, confirmed: null, retest: { date: day, price: 108 },
};
function result(activeDay = day, fields: Partial<UnifiedSignalsResponse> = {}): UnifiedSignalsResponse {
  return {
    enabled: true, symbol: "BTCUSDT", interval: "1d", date: activeDay, data_source: "synthetic_demo",
    market: { label: "하락 후 반등", evidence: ["급락 가속 해제"] },
    decision: { stage: "long_candidate", direction: "long", label: "롱 후보 · 재시험 지지", event_ids: [candidate.id] },
    cautions: ["장기 EMA 하락"], signals: [candidate], warnings: [],
    context: {
      ema: [{ period: 20, value: 109, direction: "up", position: "above" },
        { period: 50, value: 111, direction: "flat", position: "below" },
        { period: 200, value: null, direction: "unknown", position: "unknown" }],
      slope_recent: .0025, slope_previous: -.001, slope_bars: 3, volume_ratio: 1.4, volume_bars: 3,
      swing_slopes: [{ kind: "high", start: { date: "2021-12-15", confirmed_on: "2021-12-17", price: 120 },
        end: { date: "2021-12-25", confirmed_on: "2021-12-27", price: 110 }, bars: 10, price_per_bar: -1 }],
      candle_shape: "도지", levels: ["넥라인 108"],
    },
    ...fields,
  };
}

const candidateGuide: EventGuidance = {
  event_id: candidate.id, source_id: "breakout-1", source: "breakout", direction: "long", stage: "long_candidate",
  status: "new", occurred_on: day, reason: "별도 봉에서 지지 재시험 확인", summary: "후속 마감에서 지지 유지 확인",
  availability: "defined", next_steps: [], exits: [{ stage: "invalidated", sequence: "다음 봉부터 확인",
    through: "2022-01-14", conditions: [
      { label: "하단 이탈", field: "close", op: "lt", value: 108.15, reference: "당일 투영 하단", dynamic: true },
    ] }],
};

const engulfing: DailyBullishEngulfing = {
  shape: { status: "detected", occurred_on: day, reason: null,
    previous: { date: "2022-01-05", open: 110, high: 115, low: 104, close: 107, body_low: 107, body_high: 110, volume: 120 },
    current: { date: day, open: 107, high: 113, low: 106, close: 112, body_low: 107, body_high: 112, volume: null } },
  classification: "shape_only", manual_history: "unknown", reactions: [],
};
const supportReaction: EngulfingReaction = {
  id: "zone-reaction", source: "zone", kind: "retest", occurred_on: day, touched: true, close_response: "above",
  bottom: 106, top: 108, reference_price: 108, close: 112, drawing_id: "manual:7", version_id: "manual:7:v1", attempt_id: "attempt-1",
  anchor_id: null, structure_id: null, source_event_ids: ["breakout-1"], linked_event_ids: [candidate.id],
};

const fetchApi = vi.fn<typeof fetch>();
const panel = () => screen.getByRole("region", { name: unifiedSignalsTitle });
const toggle = () => screen.getByRole("checkbox", { name: unifiedSignalsTitle });
async function load() {
  const user = userEvent.setup();
  render(<SignalScanner nav={null} />);
  await screen.findByRole("checkbox", { name: unifiedSignalsTitle });
  return user;
}

// 숨겨 둔 실험 버튼의 동작은 플래그를 켜고 검사한다
beforeEach(() => { featureFlags.showExperimentButtons = true; });
afterEach(() => { featureFlags.showExperimentButtons = false; });

describe("통합 롱·숏 요약", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchApi.mockReset());
    vi.mocked(getDashboard).mockResolvedValue(dashboard);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
    window.history.replaceState(null, "", "/");
  });

  it("대표 구조 하나만 그리고, 원본 선택으로 종료 구조를 보거나 차트 표시를 끈다", async () => {
    window.history.replaceState(null, "", "/?view=observation");
    const ended: UnifiedEvent = { ...candidate, id: "ended", source_ids: ["ended"], direction: "short",
      stage: "expired", status: "ended", label: "더블탑 재시험 만료" };
    const orphan: UnifiedEvent = { ...candidate, id: "other", source_ids: ["unrelated"] };
    const endedShape: StructureOverlay = { ...candidateShape, event_id: ended.id, source_event_id: ended.id,
      structure_id: "ended-top", pattern: "double_top", direction: "short", stage: "expired", active: false, representative: false };
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { signals: [orphan, ended, candidate],
      structure_overlays: [{ ...candidateShape, event_id: orphan.id }, endedShape, candidateShape] })));
    const user = await load();
    const chart = screen.getByRole("button", { name: "이전 일봉 선택" });
    await waitFor(() => expect(chart).toHaveAttribute("data-chart-event", candidate.id));
    expect(screen.getByRole("checkbox", { name: "구조 보기" })).toBeChecked();
    const advanced = screen.getByText("실험 패널");
    expect(screen.getByText("급락 대응 · 실험")).not.toBeVisible();
    await user.click(advanced);
    expect(screen.getByRole("checkbox", { name: "급락 대응 · 실험" })).toBeVisible();
    await user.click(advanced);
    await user.click(screen.getByRole("checkbox", { name: "넥라인 보기" }));
    expect(chart).toHaveAttribute("data-neckline", "false");
    await user.click(screen.getByText("판정 근거와 원본 사건"));
    const card = (id: string) => within(panel().querySelector<HTMLElement>(`[data-event-id="${id}"]`)!);
    expect(card(orphan.id).queryByRole("button")).toBeNull();
    expect(card(candidate.id).getByRole("button", { name: "차트에서 보기" })).toHaveAttribute("aria-pressed", "true");
    await user.click(card(ended.id).getByRole("button", { name: "차트에서 보기" }));
    expect(chart).toHaveAttribute("data-chart-event", ended.id);
    expect(card(ended.id).getByRole("button")).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("checkbox", { name: "구조 보기" }));
    expect(chart).not.toHaveAttribute("data-chart-event");
    expect(screen.queryByRole("checkbox", { name: "넥라인 보기" })).toBeNull();
    await user.click(card(candidate.id).getByRole("button"));
    expect(chart).toHaveAttribute("data-chart-event", candidate.id);
    expect(fetchApi).toHaveBeenCalledTimes(1);
  });

  it("날짜·주봉 전환 중 이전 구조를 지우고 늦은 응답도 그리지 않는다", async () => {
    window.history.replaceState(null, "", "/?view=observation");
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { structure_overlays: [candidateShape] })));
    let finish!: (response: Response) => void;
    fetchApi.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const user = await load();
    const chart = screen.getByRole("button", { name: "이전 일봉 선택" });
    await waitFor(() => expect(chart).toHaveAttribute("data-chart-event", candidate.id));
    await user.click(chart);
    expect(chart).not.toHaveAttribute("data-chart-event");
    expect(screen.queryByRole("button", { name: "차트에서 보기" })).toBeNull();
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await act(async () => finish(Response.json(result("2022-01-05", { structure_overlays: [candidateShape] }))));
    expect(screen.getByRole("radio", { name: "1W" })).toBeChecked();
    expect(chart).not.toHaveAttribute("data-chart-event");
    expect(screen.queryByRole("checkbox", { name: "구조 보기" })).toBeNull();
  });

  it("실시세 마지막 봉의 통합 판단이 지연되면 구조도 숨긴다", async () => {
    window.history.replaceState(null, "", "/?view=observation");
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { data_source: "market", structure_overlays: [candidateShape] })));
    await load();
    expect(await screen.findByText(/마감 시세 지연/)).toBeVisible();
    expect(screen.getByRole("button", { name: "이전 일봉 선택" })).not.toHaveAttribute("data-chart-event");
    expect(screen.queryByRole("button", { name: "차트에서 보기" })).toBeNull();
  });

  it("같은 날짜의 대시보드와 통합 판단을 다시 조회하는 동안 앞선 구조를 숨긴다", async () => {
    window.history.replaceState(null, "", "/?view=observation");
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { structure_overlays: [candidateShape] })));
    const user = await load();
    const chart = screen.getByRole("button", { name: "이전 일봉 선택" });
    await waitFor(() => expect(chart).toHaveAttribute("data-chart-event", candidate.id));
    let finishDashboard!: (data: DashboardResponse) => void;
    let finishUnified!: (response: Response) => void;
    vi.mocked(getDashboard).mockReturnValueOnce(new Promise((resolve) => { finishDashboard = resolve; }));
    fetchApi.mockImplementationOnce(() => new Promise((resolve) => { finishUnified = resolve; }));
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    expect(chart).not.toHaveAttribute("data-chart-event");
    await act(async () => finishDashboard({ ...dashboard }));
    expect(fetchApi).toHaveBeenCalledTimes(2);
    expect(chart).not.toHaveAttribute("data-chart-event");
    await act(async () => finishUnified(Response.json(result(day, { structure_overlays: [candidateShape] }))));
    expect(chart).toHaveAttribute("data-chart-event", candidate.id);
  });

  it("모양 참고일에는 지지 이력 부재·거래량 결측과 두 봉 몸통을 표시하고 원래 캔들 근거를 보존한다", async () => {
    const data = result(day, { decision: { stage: "none", direction: "neutral", label: "신호 없음", event_ids: [] },
      signals: [], daily_bullish_engulfing: engulfing });
    const props = { data, date: day, lastDate: day, loading: false, suspended: false, error: null };
    const { rerender } = render(<UnifiedSignalsPanel {...props} />);
    expect(screen.getByText("상승 장악형 · 모양 참고")).toBeVisible();
    expect(screen.getByText("신호 없음")).toHaveAttribute("data-stage", "none");
    expect(screen.getByText("장기 EMA 하락")).toBeVisible();
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const prices = within(screen.getByRole("group", { name: `${day} 상승 장악형 근거` }));
    expect(prices.getByText(/몸통 107 ~ 110 USDT/)).toBeVisible();
    expect(prices.getByText(/몸통 107 ~ 112 USDT · 거래량 미확인/)).toBeVisible();
    expect(prices.getByText("당시 수동 도형 이력 미확인")).toBeVisible();
    expect(prices.getByText("모양만으로 후속 진입 조건을 확정하지 않음")).toBeVisible();
    expect(screen.getByText("캔들 모양 · 도지")).toBeVisible();
    rerender(<UnifiedSignalsPanel {...props} data={{ ...data, daily_bullish_engulfing: { ...engulfing, manual_history: "recorded" } }} />);
    expect(prices.getByText("확인된 지지 반응 없음")).toBeVisible();
    expect(prices.queryByText("당시 수동 도형 이력 미확인")).toBeNull();
    rerender(<UnifiedSignalsPanel {...props} date="2022-01-07" loading />);
    expect(screen.queryByText("상승 장악형 · 모양 참고")).toBeNull();
    expect(screen.queryByRole("group", { name: `${day} 상승 장악형 근거` })).toBeNull();
  });

  it.each(["recorded", "unknown"] as const)("위치 계산 실패 시 모양만 확정하고 지지 판정은 보류한다 · 수동 이력 %s", async (history) => {
    const data = result(day, { market: null, context: null, signals: [], warnings: ["원본 조회 보류"],
      decision: { stage: "unknown", direction: "neutral", label: "통합 판단 보류", event_ids: [] },
      daily_bullish_engulfing: { ...engulfing, manual_history: history, position_status: "unavailable" } });
    render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} loading={false} suspended={false} error={null} />);
    const summary = within(panel().querySelector("dl")!);
    expect(summary.getByText("지지 반응 판정 보류")).toBeVisible();
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const evidence = within(screen.getByRole("group", { name: `${day} 상승 장악형 근거` }));
    expect(evidence.getByText("직전 음봉 · 2022-01-05")).toBeVisible();
    expect(evidence.getByText("지지 반응 판정 보류")).toBeVisible();
    expect(evidence.queryByText(/반응 없음/)).toBeNull();
    expect(Boolean(evidence.queryByText("당시 수동 도형 이력 미확인"))).toBe(history === "unknown");
  });

  it.each(["support_watch", "candidate_evidence"] as const)("지지 반응 분류와 원본 사건의 안내를 구분한다 · %s", async (mode) => {
    const label = mode === "support_watch" ? "롱 관찰 · 지지 반응 동반 상승 장악형" : "상승 장악형 · 기존 롱 후보의 추가 근거";
    const detection = { ...engulfing, classification: mode, manual_history: "recorded" as const, reactions: [supportReaction] };
    const event: UnifiedEvent = { ...candidate, bullish_engulfing: [detection], stage: mode === "support_watch" ? "watch" : "long_candidate",
      label: mode === "support_watch" ? "급락 기준대 재시험 관찰" : candidate.label };
    const guide = { ...candidateGuide, stage: event.stage };
    const data = result(day, { signals: [event], decision: { ...result().decision, stage: event.stage, label: event.label }, daily_bullish_engulfing: detection,
      guidance: { date: day, conflict: null, events: [guide] } });
    render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} loading={false} suspended={false} error={null} />);
    expect(screen.getByText(label)).toBeVisible();
    expect(within(panel().querySelector("dl")!).getByText(guide.summary)).toBeVisible();
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const detail = within(screen.getByRole("group", { name: `${day} 상승 장악형 근거` }));
    expect(detail.getByText("수동 지지 존 · 지지 재시험")).toBeVisible();
    expect(detail.getByText("지지 106 ~ 108 USDT · 접촉 확인")).toBeVisible();
    expect(detail.getByText("종가 112 USDT · 상단 위 마감")).toBeVisible();
    expect(detail.getByText("도형 버전 · manual:7:v1")).toBeVisible();
    expect(detail.getByText("반응 원본 사건 ID · breakout-1")).toBeVisible();
    expect(detail.getByText("연결 통합 사건 ID · shared-retest")).toBeVisible();
    expect(within(screen.getByRole("list", { name: "롱 방향 근거" })).getAllByRole("listitem")).toHaveLength(1);
  });

  it("후보 유지일에는 발생 당시 장악형을 후보 상세에 남기고 당일 모양을 다시 표시하지 않는다", async () => {
    const later = "2022-01-07";
    const event = { ...candidate, status: "maintained" as const, bullish_engulfing: [{ shape: engulfing.shape, reactions: [supportReaction] }] };
    const data = result(later, { signals: [event], daily_bullish_engulfing: { ...engulfing, classification: null,
      shape: { ...engulfing.shape, status: "not_detected", occurred_on: null }, reactions: [] } });
    render(<UnifiedSignalsPanel data={data} date={later} lastDate={later} loading={false} suspended={false} error={null} />);
    expect(screen.queryByText("일봉 캔들")).toBeNull();
    expect(screen.getByText(`유지 · ${day} 발행 · 1봉 경과`)).toBeVisible();
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const card = within(screen.getByRole("listitem"));
    expect(card.getByRole("group", { name: `${day} 상승 장악형 근거` })).toBeVisible();
    expect(card.getByText("도형 버전 · manual:7:v1")).toBeVisible();
  });

  it("선택일의 대표 안내와 공유 사건의 각 원본별 가격·순서·기한을 표시한다", async () => {
    const structure: EventGuidance = { ...candidateGuide, source: "triple_bottom", source_id: "triple-1",
      summary: "넥라인 지지 확인", next_steps: [{ stage: "maintained", sequence: "후속 봉에서 두 조건을 모두 확인",
        through: "2022-01-16", conditions: [
          { label: "저가 접촉", field: "low", op: "lte", value: 108, reference: "넥라인", dynamic: false },
          { label: "종가 방어", field: "close", op: "gte", value: 108, reference: "넥라인", dynamic: false },
        ] }], exits: [] };
    const orphan = { ...structure, source_id: "unrelated", summary: "관련 없는 안내" };
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { guidance: { date: day, conflict: null,
      events: [candidateGuide, structure, orphan] } })));
    const user = await load();
    await user.click(toggle());
    const summary = within((await screen.findByText("현재 판단 근거")).closest("dl")!);
    expect(summary.getByText(candidateGuide.reason)).toBeVisible();
    expect(summary.getByText(candidateGuide.summary)).toBeVisible();
    await user.click(screen.getByText("판정 근거와 원본 사건"));
    const first = within(screen.getByRole("group", { name: "돌파·재시험의 후속 조건" }));
    expect(first.getByText("종가 < 108.15 USDT · 당일 투영 하단")).toBeVisible();
    expect(first.getByText(`변동 기준 · ${day} 마감 기준, 후속 봉에서 다시 계산`)).toBeVisible();
    expect(first.getByText("무효 · 마지막 허용일 2022-01-14 마감")).toBeVisible();
    const second = within(screen.getByRole("group", { name: "트리플바텀의 후속 조건" }));
    expect(screen.queryByText("유효 기한 2022-01-14 마감까지")).toBeNull();
    expect(second.getByText("유지 · 마지막 허용일 2022-01-16 마감")).toBeVisible();
    expect(second.getByText("후속 봉에서 두 조건을 모두 확인")).toBeVisible();
    expect(second.getByText("저가 ≤ 108 USDT · 넥라인")).toBeVisible();
    expect(second.getByText("종가 ≥ 108 USDT · 넥라인")).toBeVisible();
    expect(first.queryByText("넥라인 지지 확인")).toBeNull();
    expect(screen.queryByText(orphan.summary)).toBeNull();
  });

  it("연결 숏 후보의 존 마감일과 고정 기한 없는 상승 대응을 원본별로 표시한다", async () => {
    const event: UnifiedEvent = { ...candidate, stage: "short_candidate", direction: "short",
      label: "숏 후보 · 지지 재시험 실패", sources: ["breakout", "rise"], source_ids: ["breakout-1", "rise-1"] };
    const zoneGuide: EventGuidance = { ...candidateGuide, stage: event.stage, direction: event.direction,
      exits: candidateGuide.exits.map((path) => ({ ...path, through: "2022-01-09" })) };
    const riseGuide = { ...zoneGuide, source: "rise", source_id: "rise-1",
      exits: zoneGuide.exits.map((path) => ({ ...path, through: null })) };
    const data = result(day, { signals: [event], decision: { stage: event.stage, direction: event.direction,
      label: event.label, event_ids: [event.id] }, guidance: { date: day, conflict: null, events: [zoneGuide, riseGuide] } });
    render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} loading={false} suspended={false} error={null} />);
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const zone = within(screen.getByRole("group", { name: "돌파·재시험의 후속 조건" }));
    const rise = within(screen.getByRole("group", { name: "상승 대응의 후속 조건" }));
    expect(zone.getByText("무효 · 마지막 허용일 2022-01-09 마감")).toBeVisible();
    expect(zone.queryByText("이 원본의 후속 조건에 고정 기한 없음")).toBeNull();
    expect(rise.getByText("이 원본의 후속 조건에 고정 기한 없음")).toBeVisible();
    expect(screen.queryByText(/2022-01-14/)).toBeNull();
  });

  it("충돌의 유형과 양측의 개별 다음 확인을 같은 요약에서 읽는다", () => {
    const short: UnifiedEvent = { ...candidate, id: "opposite", source_ids: ["opposite"], sources: ["rise"],
      stage: "watch", direction: "short", status: "maintained", label: "저항 재시험 관찰" };
    const other: EventGuidance = { ...candidateGuide, event_id: short.id, source_id: short.id, source: "rise",
      stage: "watch", direction: "short", status: "maintained", availability: "no_followup",
      reason: "이전 고점에서 반락", summary: "기존 저항의 해제 조건 확인", exits: [] };
    const data = result(day, { signals: [candidate, short], decision: { stage: "conflict", direction: "neutral",
      label: "롱·숏 근거 충돌", event_ids: [candidate.id, short.id] }, guidance: { date: day,
      events: [candidateGuide, other], conflict: { kind: "candidate_evidence", label: "롱 후보와 숏 관찰 근거" } } });
    render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} loading={false} suspended={false} error={null} />);
    const summary = within(panel().querySelector("dl")!);
    expect(summary.getByText("롱 후보와 숏 관찰 근거")).toHaveAttribute("data-conflict-kind", "candidate_evidence");
    expect(summary.getByText("다음 확인 · " + candidateGuide.summary)).toBeVisible();
    expect(summary.getByText("다음 확인 · " + other.summary)).toBeVisible();
  });

  it("연결된 더블탑·상승 관찰 종료는 두 원본의 서로 다른 가격과 종료 근거를 각각 표시한다", async () => {
    const event: UnifiedEvent = { ...candidate, id: "rise-release", stage: "invalidated", direction: "short",
      status: "ended", label: "고점 관찰 해제", sources: ["rise", "double_top"], source_ids: ["rise-release", "double-release"],
      reference_price: 111.1, invalidation: "종가 111.1 초과", valid_through: null };
    const rise = { ...candidateGuide, event_id: event.id, source_id: event.id, source: "rise", stage: event.stage,
      direction: event.direction, status: event.status, availability: "ended" as const, next_steps: [], exits: [],
      reference_price: 111.1, invalidation: null };
    const top = { ...rise, source: "double_top", source_id: "double-release", reference_price: 110, invalidation: "종가 111.1 초과" };
    const data = result(day, { signals: [event], decision: { stage: event.stage, direction: event.direction,
      label: event.label, event_ids: [event.id] }, guidance: { date: day, conflict: null, events: [rise, top] } });
    render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} loading={false} suspended={false} error={null} />);
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const riseGroup = within(screen.getByRole("group", { name: "상승 대응의 후속 조건" }));
    const topGroup = within(screen.getByRole("group", { name: "더블탑의 후속 조건" }));
    expect(riseGroup.getByText("원본 기준 가격 111.1 USDT")).toBeVisible();
    expect(topGroup.getByText("원본 기준 가격 110 USDT")).toBeVisible();
    expect(topGroup.getByText("종료 당시 조건 · 종가 111.1 초과")).toBeVisible();
    expect(riseGroup.queryByText(/종료 당시 조건/)).toBeNull();
    expect(screen.queryByText("무효 조건 · 종가 111.1 초과")).toBeNull();
  });

  it("기능 OFF, 미확인, 날짜 불일치, 조회 중·실패에는 이전 안내를 표시하지 않는다", () => {
    const data = result(day, { guidance: { date: day, conflict: null, events: [candidateGuide] } });
    const props = { data, date: day, lastDate: day, loading: false, suspended: false, error: null };
    const { rerender } = render(<UnifiedSignalsPanel {...props} />);
    expect(screen.getByText("다음 확인")).toBeVisible();
    for (const changed of [
      { data: result() }, { data: { ...data, enabled: false } }, { date: "2022-01-05" },
      { data: { ...data, guidance: { ...data.guidance!, date: "2022-01-05" } } },
      { data: { ...data, decision: { ...data.decision, stage: "unknown" as const } } },
      { loading: true }, { suspended: true }, { error: "조회 실패" },
    ]) {
      rerender(<UnifiedSignalsPanel {...props} {...changed} />);
      expect(screen.queryByText("다음 확인")).toBeNull();
      expect(screen.queryByText(candidateGuide.summary)).toBeNull();
    }
  });

  it.each([
    ["no_followup", "long_exit", "원본에 정의된 후속 단계 없음"],
    ["insufficient", "watch", "후속 조건을 확인할 자료 부족"],
    ["ended", "expired", "종료된 사건"],
  ] as const)("원본 안내의 상태를 구분하고 없는 후속 단계를 만들지 않는다 · %s", async (availability, stage, label) => {
    const event = { ...candidate, stage, status: availability === "ended" ? "ended" as const : "new" as const };
    const guide: EventGuidance = { ...candidateGuide, stage, status: event.status, availability,
      summary: label, next_steps: [], exits: [] };
    const data = result(day, { signals: [event], decision: { stage, direction: event.direction,
      event_ids: [event.id], label: "원본 단계" }, guidance: { date: day, conflict: null, events: [guide] } });
    render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} loading={false} suspended={false} error={null} />);
    if (stage === "long_exit") {
      expect(within(panel().querySelector("dl")!).getByText("롱 보유 시 다음 확인")).toBeVisible();
    }
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const source = within(screen.getByRole("group", { name: "돌파·재시험의 후속 조건" }));
    expect(source.getByText(label)).toBeVisible();
    expect(source.queryByText("다음 단계")).toBeNull();
    expect(source.queryByText("유지·종료 조건")).toBeNull();
    expect(screen.queryByText("유효 기한 2022-01-14 마감까지")).toBeNull();
    expect(source.queryByText("이 원본의 후속 조건에 고정 기한 없음")).toBeNull();
    if (availability === "ended") {
      expect(screen.getByText("종료 당시 조건 · 종가 108 미만")).toBeVisible();
      expect(screen.queryByText("무효 조건 · 종가 108 미만")).toBeNull();
    }
  });

  it("UTC 자정과 절전 복귀에 차트와 패널이 같은 마감일로 실제 시세의 현재 판단만 보류한다", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2022-01-07T23:59:59.900Z"));
    window.history.replaceState(null, "", "/?view=observation");
    let dataSource = "market";
    fetchApi.mockImplementation(async (url) => {
      const activeDay = new URL(String(url), "http://localhost").searchParams.get("date")!;
      return Response.json(result(activeDay, { data_source: dataSource, structure_overlays: [candidateShape] }));
    });
    const { rerender } = render(<SignalScanner nav={null} />);
    await act(async () => {});
    const chart = () => screen.getByRole("button", { name: "이전 일봉 선택" });
    expect(within(panel()).getByText("롱 후보 · 재시험 지지")).toBeVisible();
    expect(chart()).toHaveAttribute("data-chart-event", candidate.id);
    act(() => { vi.advanceTimersByTime(101); });
    expect(within(panel()).getByRole("status")).toHaveTextContent(`차트 마지막 일봉 ${day} / 기대 마감일 2022-01-07 UTC`);
    expect(within(panel()).queryByText("롱 후보 · 재시험 지지")).toBeNull();
    expect(chart()).not.toHaveAttribute("data-chart-event");
    await act(async () => { fireEvent.click(chart()); });
    expect(within(panel()).getByText("롱 후보 · 재시험 지지")).toBeVisible();
    act(() => { vi.setSystemTime(new Date("2022-01-11T02:00:00Z")); window.dispatchEvent(new Event("focus")); });
    expect(within(panel()).getByRole("status")).toHaveTextContent("기대 마감일 2022-01-10");
    for (const source of ["fixed_fixture", "synthetic_demo"]) {
      dataSource = source;
      await act(async () => { rerender(<SignalScanner key={source} nav={null} />); });
      expect(within(panel()).queryByRole("status")).toBeNull();
      expect(within(panel()).getByText("롱 후보 · 재시험 지지")).toBeVisible();
    }
  });

  it("일봉으로 되돌아간 뒤 도착한 이전 주봉 응답이 봉 간격과 선택일을 덮어쓰지 않는다", async () => {
    const user = await load();
    let complete!: (value: DashboardResponse) => void;
    vi.mocked(getDashboard).mockReturnValueOnce(new Promise((resolve) => { complete = resolve; }));
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await user.click(screen.getByRole("radio", { name: "1D" }));
    await act(async () => complete({ ...dashboard, candles: [{ ...dashboard.candles[0], date: "2021-12-27" }] }));
    expect(screen.getByRole("radio", { name: "1D" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: unifiedSignalsTitle })).toBeVisible();
  });

  it("일봉에서 시작한 오래된 새로고침 실패가 새로 연 주봉에 남지 않는다", async () => {
    const user = await load();
    let rejectOld!: (reason: Error) => void;
    vi.mocked(getDashboard).mockReturnValueOnce(new Promise((_resolve, reject) => { rejectOld = reject; }));
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.getByRole("radio", { name: "1W" })).toBeChecked());
    await act(async () => rejectOld(new Error("이전 일봉 조회 실패")));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("radio", { name: "1W" })).toBeChecked();
  });

  it("실사용 주소에서 통합 조회만 열고 새로고침 실패 중에는 앞선 판단을 숨긴다", async () => {
    window.history.replaceState(null, "", "/?view=observation");
    fetchApi.mockResolvedValueOnce(Response.json(result()));
    const user = await load();
    expect(toggle()).toBeChecked();
    expect(await within(panel()).findByText("롱 후보 · 재시험 지지")).toBeVisible();
    expect(screen.queryByRole("checkbox", { name: "구조 보기" })).toBeNull();
    expect(screen.queryByText("실험 패널")).toBeNull();
    expect(screen.getByRole("checkbox", { name: "급락 대응 · 실험" })).toBeVisible();
    expect(within(panel()).getByText(`신규 · ${day} 발행 · 0봉 경과`)).toBeVisible();
    vi.mocked(getDashboard).mockRejectedValueOnce(new Error("시세 중단"));
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    expect(await within(panel()).findByText("시세 갱신 실패 · 통합 판단 보류")).toBeVisible();
    expect(within(panel()).queryByText("롱 후보 · 재시험 지지")).toBeNull();
    const later = "2022-01-07";
    vi.mocked(getDashboard).mockResolvedValueOnce({ ...dashboard, candles: [...dashboard.candles, { ...dashboard.candles[1], date: later }],
      date_range: { ...dashboard.date_range, max: later } });
    fetchApi.mockResolvedValueOnce(Response.json(result(later, { signals: [{ ...candidate, status: "maintained" }] })));
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    expect(await within(panel()).findByText(`유지 · ${day} 발행 · 1봉 경과`)).toBeVisible();
    expect(panel()).toHaveAttribute("data-date", later);
    expect(fetchApi.mock.calls.map(([url]) => new URL(String(url), "http://localhost").search)).toEqual([`?date=${day}`, `?date=${later}`]);
    await user.click(toggle());
    expect(screen.queryByRole("region", { name: unifiedSignalsTitle })).toBeNull();
  });

  it("과거 마감봉을 선택한 채로 갱신하면 선택일의 판단을 다시 조회한다", async () => {
    window.history.replaceState(null, "", "/?view=observation");
    fetchApi.mockImplementation(async (url) => {
      const activeDay = new URL(String(url), "http://localhost").searchParams.get("date")!;
      return Response.json(result(activeDay));
    });
    const user = await load();
    await within(panel()).findByText("롱 후보 · 재시험 지지");
    await user.click(screen.getByRole("button", { name: "이전 일봉 선택" }));
    await waitFor(() => expect(panel()).toHaveAttribute("data-date", "2022-01-05"));
    vi.mocked(getDashboard).mockResolvedValueOnce({ ...dashboard, candles: [...dashboard.candles, { ...dashboard.candles[1], date: "2022-01-07" }],
      date_range: { ...dashboard.date_range, max: "2022-01-07" } });
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    await waitFor(() => expect(fetchApi).toHaveBeenCalledTimes(3));
    expect(panel()).toHaveAttribute("data-date", "2022-01-05");
  });

  it("새로고침 실패 시 남아 있는 차트의 마지막 날짜와 오류를 함께 표시한다", async () => {
    const user = await load();
    vi.mocked(getDashboard).mockRejectedValueOnce(new Error("마감 시세를 확인할 수 없습니다."));
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    const warning = await screen.findByRole("alert");
    expect(warning).toHaveTextContent(day);
    expect(warning).toHaveTextContent("마감 시세를 확인할 수 없습니다.");
    await user.click(screen.getByRole("button", { name: "데이터 새로고침" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  });

  it("기본 OFF이고 한 번의 선택일 조회로 요약 세 줄과 합쳐진 원본 사건을 표시한다", async () => {
    fetchApi.mockResolvedValueOnce(Response.json(result()));
    const user = await load();
    expect(toggle()).not.toBeChecked();
    expect(fetchApi).not.toHaveBeenCalled();
    await user.click(toggle());
    const region = within(panel());
    const decision = await region.findByText("롱 후보 · 재시험 지지");
    expect(decision).toHaveAttribute("data-direction", "long");
    expect(panel().parentElement!.querySelector("section")).toBe(panel());
    expect(region.getByText("하락 후 반등")).toBeVisible();
    expect(region.getByText("장기 EMA 하락")).toBeVisible();
    expect(region.getByText("저가 107.9에서 지지 회복")).not.toBeVisible();
    await user.click(region.getByText("판정 근거와 원본 사건"));
    expect(region.getByText("EMA20 109 · 상승 · 종가가 선 위")).toBeVisible();
    expect(region.getByText("EMA200 미확인")).toBeVisible();
    expect(region.getByText(/최근 3봉 \+0.25%\/봉 · 직전 3봉 -0.1%\/봉/)).toBeVisible();
    expect(region.getByText(/직전 3봉 평균 대비 1.4배/)).toBeVisible();
    expect(region.getByText("캔들 모양 · 도지")).toBeVisible();
    const events = within(region.getByRole("list", { name: "롱 방향 근거" }));
    expect(region.getByText(/고점 기울기 · 하락 -1 USDT\/봉/)).toBeVisible();
    expect(region.getByText("저점 기울기 · 확정점 부족")).toBeVisible();
    expect(events.getByText("재시험일 2022-01-05")).toBeVisible();
    expect(events.getAllByRole("listitem")).toHaveLength(1);
    expect(events.getByText("출처 · 돌파·재시험 · 트리플바텀")).toBeVisible();
    expect(events.getByText("원본 사건 ID · breakout-1 · triple-1")).toBeVisible();
    expect(events.getByText("연결 사건 ID · neckline-1")).toBeVisible();
    expect(events.getByText("무효 조건 · 종가 108 미만")).toBeVisible();
    expect(fetchApi.mock.calls.map(([url]) => new URL(String(url), "http://localhost").pathname))
      .toEqual(["/api/unified-signals"]);
    await user.click(screen.getByRole("radio", { name: "1W" }));
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: unifiedSignalsTitle })).toBeNull());
    expect(screen.queryByRole("region", { name: unifiedSignalsTitle })).toBeNull();
    expect(fetchApi).toHaveBeenCalledTimes(1);
  });

  it("충돌일에는 방향별 근거를 모두 남기고 대표 줄은 후보 색을 사용하지 않는다", async () => {
    const short: UnifiedEvent = { ...candidate, id: "short-watch", direction: "short", stage: "watch", label: "고점 재시도 실패" };
    fetchApi.mockResolvedValueOnce(Response.json(result(day, {
      signals: [candidate, short],
      decision: { stage: "conflict", direction: "neutral", label: "롱·숏 근거 충돌", event_ids: [candidate.id, short.id] },
    })));
    const user = await load();
    await user.click(toggle());
    const region = within(panel());
    expect(await region.findByText("롱·숏 근거 충돌")).toHaveAttribute("data-direction", "warning");
    await user.click(region.getByText("판정 근거와 원본 사건"));
    expect(within(region.getByRole("list", { name: "롱 방향 근거" })).getByText(candidate.label)).toBeVisible();
    expect(within(region.getByRole("list", { name: "숏 방향 근거" })).getByText(short.label)).toBeVisible();
  });

  it("같은 충돌에서 당일 회복과 714봉 유지된 숏 관찰의 발행일·해제 조건을 구분한다", async () => {
    const date = "2024-01-26";
    const recovery: UnifiedEvent = { ...candidate, id: "daily", source_ids: ["daily"], sources: ["rise"],
      occurred_on: date, stage: "watch", label: "이탈 지지 종가 회복", reference_price: 41500,
      valid_through: null, invalidation: null, retest_on: null, evidence: [] };
    const old: UnifiedEvent = { ...recovery, id: "prior", source_ids: ["prior"],
      direction: "short", label: "고점 재시도 실패", status: "maintained", occurred_on: "2022-02-11",
      reference_price: 47990, invalidation: "종가 48469.9 초과" };
    const data = result(date, { signals: [recovery, old], context: { ...result().context!, explanations: {
      single_bar_ids: [recovery.id], support: null, resistance: null, evidence: [], cautions: [],
      volume: { state: "average", current: 100, prior_mean: 100, ratio: 1, lookback: 3, label: "평균 거래량" },
      slope: { direction: "flat", change: "steady", label: "횡보" },
    } }, decision: { stage: "conflict", direction: "neutral",
      label: "중립 · 롱·숏 근거 충돌", event_ids: [recovery.id, old.id] } });
    render(<UnifiedSignalsPanel data={data} date={date} lastDate={date} loading={false} error={null} suspended={false} />);
    const summary = within(panel().querySelector("dl")!);
    expect(summary.getByText("관찰 · 신규 · 2024-01-26 발행 · 0봉 경과")).toBeVisible();
    expect(summary.getByText("관찰 · 유지 · 2022-02-11 발행 · 714봉 경과")).toBeVisible();
    await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
    const long = within(screen.getByRole("list", { name: "롱 방향 근거" }));
    const short = within(screen.getByRole("list", { name: "숏 방향 근거" }));
    expect(long.getByText("당일 마감에만 표시하는 관찰")).toBeVisible();
    expect(long.queryByText(/고정 기한|해제 조건/)).toBeNull();
    expect(short.getByText("기준 가격 47,990")).toBeVisible();
    expect(short.getByText("관찰 해제 조건 · 종가 48469.9 초과")).toBeVisible();
    expect(short.getByText("선택일에도 유지 · 원본에 고정 기한 없음")).toBeVisible();
  });

  it.each([
    ["동일한 사건 없음", []],
    ["원본 ID 없음", [{ ...candidate, source_ids: [] }]],
    ["종료된 원본", [{ ...candidate, status: "ended" }]],
    ["다른 방향 원본", [{ ...candidate, direction: "short" }]],
  ] satisfies [string, UnifiedEvent[]][])("후보의 원본 근거를 확인할 수 없으면 보류한다 · %s", async (_case, signals) => {
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { signals })));
    const user = await load();
    await user.click(toggle());
    const decision = await within(panel()).findByText("판단 보류 · 후보 원본 미확인");
    expect(decision).toHaveAttribute("data-stage", "unknown");
    expect(decision).not.toHaveAttribute("data-direction");
    expect(within(panel()).queryByText("롱 후보 · 재시험 지지")).toBeNull();
  });

  it("선택일이 바뀌면 늦은 응답을 취소하고 새 날의 판단 보류 사유를 보여준다", async () => {
    let finish!: (response: Response) => void;
    fetchApi.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    fetchApi.mockResolvedValueOnce(Response.json(result("2022-01-05", {
      market: null, context: null, signals: [], cautions: [], warnings: ["도형 이력 조회 보류"],
      decision: { stage: "unknown", direction: "neutral", label: "근거 미확인", event_ids: [] },
    })));
    const user = await load();
    await user.click(toggle());
    expect(within(panel()).getByRole("status")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "이전 일봉 선택" }));
    await within(panel()).findByText("근거 미확인");
    expect(within(panel()).getByText("도형 이력 조회 보류")).toBeVisible();
    expect(fetchApi.mock.calls[0][1]?.signal?.aborted).toBe(true);
    await act(async () => finish(Response.json(result())));
    expect(panel()).toHaveAttribute("data-date", "2022-01-05");
    expect(within(panel()).queryByText("롱 후보 · 재시험 지지")).toBeNull();
  });

  it("서버 OFF, 다른 날짜의 응답, 요청 오류를 각각 표시한다", async () => {
    fetchApi.mockResolvedValueOnce(Response.json(result(day, { enabled: false })));
    fetchApi.mockResolvedValueOnce(Response.json(result()));
    fetchApi.mockResolvedValueOnce(new Response(null, { status: 503 }));
    const user = await load();
    await user.click(toggle());
    await waitFor(() => expect(screen.queryByRole("region", { name: unifiedSignalsTitle })).not.toBeInTheDocument());   // 꺼진 기능은 아무것도 안 보인다
    await user.click(screen.getByRole("button", { name: "이전 일봉 선택" }));
    expect(await within(panel()).findByRole("alert")).toHaveTextContent("선택한 BTCUSDT 일봉");
    await user.click(toggle());
    await user.click(toggle());
    expect(await within(panel()).findByRole("alert")).toHaveTextContent("조회 실패 (503)");
  });
});
