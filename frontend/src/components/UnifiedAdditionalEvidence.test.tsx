import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { RoundedStructure, UnifiedContext, UnifiedEvent, UnifiedSignalsResponse } from "../api/unifiedSignals";
import UnifiedSignalsPanel from "./UnifiedSignalsPanel";

const day = "2022-01-20";
const context: UnifiedContext = {
  ema: [], slope_recent: .001, slope_previous: -.001, slope_bars: 3,
  volume_ratio: 2, volume_bars: 3, candle_shape: "망치형", levels: ["수평선 접촉"],
};
const explanations: NonNullable<UnifiedContext["explanations"]> = {
  volume: { state: "high", current: 200, prior_mean: 100, ratio: 2, lookback: 3, label: "거래량 2.00배 · 직전 3봉 평균 대비 고거래량" },
  slope: { direction: "up", change: "reversal", label: "종가 로그 기울기 · 하락에서 상승 전환" },
  resistance: { price: 102, distance: 2, distance_pct: 2, source: "수평선", source_id: "upper-line" }, support: null,
  evidence: ["넥라인 재시험과 망치형 반응", "종가가 EMA20 위"], cautions: ["장기 EMA 하락", "상위 저항 근접"],
};
function sample(pattern: RoundedStructure["pattern"]): UnifiedEvent {
  const bottom = pattern === "rounded_bottom";
  return {
    id: "original", source_ids: ["original", "rounded-retest"], related_ids: ["previous-step"],
    sources: ["breakout", pattern], stage: bottom ? "long_candidate" : "short_candidate", direction: bottom ? "long" : "short",
    label: bottom ? "롱 후보" : "숏 후보", status: "new", occurred_on: day, retest_on: day,
    reference_price: 100, invalidation: bottom ? "종가 100 미만" : "종가 100 이상", valid_through: "2022-01-25", evidence: [],
    rounded: { pattern, structure_id: "shape", started_on: "2022-01-01", detected_on: "2022-01-17", detected_close: bottom ? 99 : 101,
      boundary_price: 100, boundary_on: "2022-01-03", confirmed_on: "2022-01-18", retest_on: day, issued_close: bottom ? 101 : 99,
      phases: [{ stage: "turn", start_on: "2022-01-14", end_on: "2022-01-17", start_price: bottom ? 96 : 104,
        end_price: bottom ? 99 : 101, change_pct: bottom ? 3.125 : -2.884615 }] },
  };
}
async function open(signals: UnifiedEvent[] = [], facts = context) {
  const first = signals[0];
  const data: UnifiedSignalsResponse = {
    symbol: "BTCUSDT", interval: "1d", date: day, enabled: true, data_source: "synthetic_demo",
    market: { label: "횡보", evidence: [] }, decision: first
      ? { stage: first.stage, direction: first.direction, label: first.label, event_ids: [first.id] }
      : { stage: "none", direction: "neutral", label: "신호 없음", event_ids: [] },
    signals, context: facts, cautions: ["장기 EMA 하락"], warnings: [],
  };
  render(<UnifiedSignalsPanel data={data} date={day} lastDate={day} observation loading={false} error={null} suspended={false} />);
  await userEvent.click(screen.getByText("판정 근거와 원본 사건"));
}

describe("통합 일봉의 둥근 구조와 확대 설명", () => {
  it("추가 자료가 없는 기존 응답의 거래량 및 구조 설명을 유지한다", async () => {
    await open();
    expect(screen.getByText("거래량 · 직전 3봉 평균 대비 2배")).toBeVisible();
    expect(screen.getByText("선택일 차트 구조 신호 없음")).toBeVisible();
    expect(screen.queryByText("당시 확인된 상위 저항 없음")).toBeNull();
  });

  it.each(["rounded_bottom", "rounded_top"] as const)("같은 재시험을 원본 한 카드에 표시한다 · %s", async (pattern) => {
    await open([sample(pattern)], { ...context, explanations });
    const cards = screen.getAllByRole("listitem");
    expect(cards).toHaveLength(1);
    const card = within(cards[0]);
    const bottom = pattern === "rounded_bottom";
    expect(card.getByText(`출처 · 돌파·재시험 · ${bottom ? "둥근 바닥" : "둥근 천장"}`)).toBeVisible();
    expect(card.getByText("형성 시작 2022-01-01")).toBeVisible();
    expect(card.getByText(`최초 탐지 2022-01-17 · 종가 ${bottom ? 99 : 101}`)).toBeVisible();
    expect(card.getByText(`${bottom ? "상단" : "하단"} 경계 100 · 2022-01-03`)).toBeVisible();
    expect(card.getByText(`경계 종가 ${bottom ? "돌파" : "이탈"} 확인 2022-01-18`)).toBeVisible();
    expect(card.getByText(`이 단계의 발행 종가 ${bottom ? 101 : 99}`)).toBeVisible();
    expect(card.getByText(bottom ? /상승 전환.*3\.125%/ : /하락 전환.*-2\.884615%/)).toBeVisible();
    expect(card.getByText(`재시험일 ${day}`)).toBeVisible();
    expect(card.getByText("구조 ID · shape")).toBeVisible();
    expect(card.getByText("원본 사건 ID · original · rounded-retest")).toBeVisible();
    expect(card.getByText("연결 사건 ID · previous-step")).toBeVisible();
  });

  it("거래량·기울기와 근접 장애물·원본을 연결하고 반대 근거는 주의로 표시한다", async () => {
    await open([], { ...context, explanations });
    expect(screen.getByText(explanations.volume.label)).toBeVisible();
    expect(screen.getByText(explanations.slope.label)).toBeVisible();
    expect(screen.getByText("종가에서 2 USDT (2%)")).toBeVisible();
    expect(screen.getByText("근거 ID · upper-line")).toBeVisible();
    expect(screen.getByText("당시 확인된 하위 지지 없음")).toBeVisible();
    expect(screen.getByText("넥라인 재시험과 망치형 반응")).toBeVisible();
    expect(screen.getByText("주의 · 상위 저항 근접")).toBeVisible();
    expect(screen.getAllByText(/장기 EMA 하락/)).toHaveLength(1);
  });
});
