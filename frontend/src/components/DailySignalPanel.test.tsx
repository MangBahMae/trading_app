// 일봉 신호 패널(설계 문서 2-8): 날짜와 추세, 롱/숏 카드, 센 신호, 선 아래 회색 글씨. props만으로 렌더하므로 백엔드가 필요 없다.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import DailySignalPanel from "./DailySignalPanel";
import { headerDate, lastSignalText } from "./dailySignal";
import answers from "../test-fixtures/dailyPanelAnswers.json";
import { countedRows, excludedRows, noteRows, sideCounts } from "../test-fixtures/dailyPanel";
import type { Candle, DashboardResponse, Direction, EmaCross, RiskInfo, SignalItem } from "../types";

const candle: Candle = {
  date: "2026-02-01", open: 100, high: 110, low: 90, close: 105, volume: 1,
  ema9: null, ema20: null, ema50: null, ema200: null, rsi: null,
};
const none: RiskInfo = { level: 0, stage: "없음", conditions: [] };
const caution: RiskInfo = { level: 1, stage: "주의", conditions: ["역배열"] };
const danger: RiskInfo = { level: 2, stage: "위험", conditions: ["역배열", "장대음봉"] };
const counted = (text: string, side: Direction, more: Partial<SignalItem> = {}): SignalItem =>
  ({ text, direction: side, risk: { side, ...none }, ...more });
const blocked = (text: string, side: Direction): SignalItem => ({ text, direction: "reference", risk: { side, ...danger } });
const climax = (stage: RiskInfo["stage"], level: number): SignalItem =>
  ({ text: "투매 소진 · 거래량 평소의 3.1배", direction: "long", risk: { side: "long", level, stage, conditions: [] } });
// 급등락 구간이라 빠진 장악형은 위험 단계와 무관해서 risk가 없다
const surge: Record<Direction, SignalItem> = {
  long: { text: "장악형 상승 - 롱 신호 (급락 구간 - 카운트 제외)", direction: "reference", risk: null },
  short: { text: "장악형 하락 - 숏 신호 (시세분출 구간 - 카운트 제외)", direction: "reference", risk: null },
};
// EMA50을 위로 넘은 첫날과 급락 뒤 바닥의 캔들도 위험 단계와 무관하게 빠진다(롱에서 뺀 것)
const crossed: SignalItem = { text: "EMA50 위로 마감 · 3일 버티면 돌파", direction: "reference", risk: null };
const crossedWide: SignalItem = { text: "EMA50 위로 마감 · 이평선 5.0% 벌어짐", direction: "reference", risk: null };
const floor = (shape: string): SignalItem => ({ text: `바닥 ${shape}`, direction: "reference", risk: null });
const other: SignalItem = { text: "다른 참고 신호", direction: "reference", risk: null };

const signals: SignalItem[] = [
  blocked("7.0% 하락 뒤 도지 - 롱 위험 (역배열·장대음봉)", "long"),
  counted("EMA200 저항", "short"),
  counted("EMA50 지지", "long"),
  counted("3.2% 하락 뒤 도지", "long", { near_zone: true }),
  surge.short,
  surge.long,
  other,
];
const panel = () => screen.getByTestId("daily-signal-panel");
const ring = (side: Direction) => screen.queryByTestId(`ring-${side}`)?.getAttribute("stroke-dasharray") ?? null;

describe("일봉 신호 패널", () => {
  it("머리줄은 월·일·요일과 추세다. '없음'은 '추세 없음'으로 쓴다", () => {
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} trend="역배열" />);
    expect(panel()).toHaveTextContent(/^2월 1일 일요일역배열/);
    expect(screen.getByRole("heading")).toHaveAttribute("title", "2026-02-01");
    rerender(<DailySignalPanel candle={candle} signals={[]} trend="없음" />);
    expect(panel()).toHaveTextContent(/^2월 1일 일요일추세 없음/);
    expect(headerDate("2026-12-24")).toBe("12월 24일 목요일");
  });

  it("카드의 개수는 센 신호만이고, 원은 전체에서 그쪽이 차지하는 만큼 칠한다. 0개면 칠하지 않는다", () => {
    const { rerender } = render(<DailySignalPanel candle={candle} signals={signals} />);
    expect(sideCounts()).toEqual(["롱 신호 2개", "숏 신호 1개"]);
    expect([ring("long"), ring("short")]).toEqual(["129.9 194.8", "64.9 194.8"]);
    rerender(<DailySignalPanel candle={candle} signals={[counted("EMA50 지지", "long"), counted("EMA200 저항", "short")]} />);
    expect([ring("long"), ring("short")]).toEqual(["97.4 194.8", "97.4 194.8"]);
    rerender(<DailySignalPanel candle={candle} signals={[counted("EMA50 지지", "long"), surge.short]} />);
    expect(sideCounts()).toEqual(["롱 신호 1개", "숏 신호 0개"]);
    expect([ring("long"), ring("short")]).toEqual(["194.8 194.8", null]);
    expect(screen.queryAllByRole("button")).toEqual([]);   // 누르는 것이 아니다
    expect(panel()).not.toHaveTextContent("%");
  });

  it("센 신호는 누르지 않아도 롱 먼저, 그다음 숏으로 모두 보인다. 뺀 신호도 보이고 다른 참고는 없다", () => {
    render(<DailySignalPanel candle={candle} signals={signals} />);
    expect(countedRows()).toEqual(["롱 EMA50 지지", "롱 3.2% 하락 뒤 도지존 근처", "숏 EMA200 저항"]);
    expect(excludedRows()).toEqual([
      "7.0% 하락 뒤 도지 - 롱 위험 (역배열·장대음봉)", "장악형 상승 - 롱 신호 (급락 구간 - 카운트 제외)",
      "장악형 하락 - 숏 신호 (시세분출 구간 - 카운트 제외)",
    ]);
    expect(panel()).not.toHaveTextContent("다른 참고 신호");
    expect(panel()).not.toHaveTextContent("신호 없음");
  });

  it("센 신호 문구 끝의 방향 말만 뗀다", () => {
    render(<DailySignalPanel candle={candle} signals={[counted("장악형 상승 - 롱 신호", "long"), counted("매물소진 - 매수 신호", "long"),
      counted("장악형 하락 - 숏 신호", "short"), counted("매물소진 - 매도 신호", "short"), counted("EMA50 돌파 · 3일 연속 위에서 마감", "long")]} />);
    expect(countedRows()).toEqual(["롱 장악형 상승", "롱 매물소진", "롱 EMA50 돌파 · 3일 연속 위에서 마감", "숏 장악형 하락", "숏 매물소진"]);
  });

  it("개수에서 뺀 신호: 위험·금지로 빠진 것, 급등락 장악형, EMA50을 넘은 첫날, 바닥 도지·망치", () => {
    const cases: SignalItem[][] = [
      [blocked("망치형 - 숏 금지", "short"), blocked("장악형 하락 - 숏 신호 - 숏 금지", "short"), surge.short],
      [surge.long], [crossed], [crossedWide], [floor("도지")], [floor("망치형")], [floor("역망치형"), crossed], [],
    ];
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} />);
    for (const items of cases) {
      rerender(<DailySignalPanel candle={candle} signals={[...items, other]} />);
      expect(excludedRows()).toEqual(items.map((s) => s.text));
      expect(sideCounts()).toEqual(["롱 신호 0개", "숏 신호 0개"]);
      expect(screen.queryByText("개수에서 뺀 신호") === null).toBe(items.length === 0);
    }
  });

  it("무효선은 그 신호 아래에, '(롱 금지 중에 뜬 신호)'는 금지 단계에서도 센 신호에만 붙는다", () => {
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[
      { ...climax("금지", 3), invalidation: "62,006 아래로 마감하면 무효" }, counted("EMA50 지지", "long", { invalidation: null }),
      counted("직전 고점 재방문 · 고점 87,396", "short", { invalidation: "87,396 위로 마감하면 무효" }), counted("EMA200 저항", "short"),
    ]} />);
    expect(countedRows()).toEqual([
      "롱 투매 소진 · 거래량 평소의 3.1배 (롱 금지 중에 뜬 신호)62,006 아래로 마감하면 무효", "롱 EMA50 지지",
      "숏 직전 고점 재방문 · 고점 87,39687,396 위로 마감하면 무효", "숏 EMA200 저항",
    ]);
    rerender(<DailySignalPanel candle={candle} signals={[climax("위험", 2)]} />);
    expect(countedRows()).toEqual(["롱 투매 소진 · 거래량 평소의 3.1배"]);
  });

  it("선 아래 회색 글씨의 순서: 위험 단계, 더블 패턴, 크로스, 무효, RSI2 종료, 뺀 신호. 개수에는 안 들어간다", () => {
    const crosses: EmaCross[] = [
      { kind: "golden", status: "crossed", price: null, text: "골든크로스 발생 (20/50)" },
      { kind: "dead", status: "notice", price: 63948.4, text: "데드크로스 예고 (50/200) · 내일 63,948 아래로 마감하면 발생 (-1.5%)" },
    ];
    const invalidated = ["06-10, 06-27 급락 저점 재방문 무효 · 59,131 아래로 마감", "05-03 직전 고점 재방문 무효 · 79,486 위로 마감"];
    const { rerender } = render(<DailySignalPanel candle={candle} signals={signals} risk={{ long: danger, short: caution }}
      doublePattern={{ long: "더블바텀 만드는 중 · 저점 40,833 · 완성선 51,100", short: "더블탑 완성 · 완성선 90,000" }}
      emaCrosses={crosses} invalidated={invalidated} rsi2End="RSI2 눌림 종료 · 10-07 신호" />);
    expect(noteRows()).toEqual([
      "롱 위험 · 역배열·장대음봉", "숏 주의 · 역배열", "더블바텀 만드는 중 / 저점 40,833 · 완성선 51,100", "더블탑 완성 / 완성선 90,000",
      ...crosses.map((c) => c.text), ...invalidated, "RSI2 눌림 종료 · 10-07 신호",
    ]);
    const notes = screen.getByRole("group", { name: "참고" });
    expect(notes.lastElementChild).toHaveTextContent(/^개수에서 뺀 신호/);
    expect(screen.getByRole("list", { name: "센 신호" }).nextElementSibling).toBe(notes);
    expect(sideCounts()).toEqual(["롱 신호 2개", "숏 신호 1개"]);
    rerender(<DailySignalPanel candle={candle} signals={[counted("EMA50 지지", "long")]} risk={{ long: none, short: none }} />);
    expect(screen.queryByRole("group", { name: "참고" })).toBeNull();   // 하나도 없으면 선도 없다
  });

  it("위험 단계는 그쪽에 센 신호, 뺀 신호, 패턴이 있거나 위험·금지일 때만 보인다", () => {
    const forbidden: RiskInfo = { level: 3, stage: "금지", conditions: ["역배열", "장대음봉", "지지 붕괴"] };
    const cases: [SignalItem[], RiskInfo, Partial<Record<Direction, string>> | undefined, string[]][] = [
      [[], caution, undefined, []],
      [[counted("EMA200 저항", "short")], caution, undefined, []],          // 숏만 있으면 롱 주의는 안 보인다
      [[counted("EMA50 지지", "long")], caution, undefined, ["롱 주의 · 역배열"]],
      [[crossed], caution, undefined, ["롱 주의 · 역배열"]],
      [[], caution, { long: "더블바텀 완성 · 완성선 51,100" }, ["롱 주의 · 역배열", "더블바텀 완성 / 완성선 51,100"]],
      [[], danger, undefined, ["롱 위험 · 역배열·장대음봉"]],
      [[], forbidden, undefined, ["롱 금지 · 역배열·장대음봉·지지 붕괴"]],
      [[counted("EMA50 지지", "long")], none, undefined, []],
    ];
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} />);
    for (const [items, long, doublePattern, expected] of cases) {
      rerender(<DailySignalPanel candle={candle} signals={items} risk={{ long, short: none }} doublePattern={doublePattern} />);
      expect(noteRows()).toEqual(expected);
    }
  });

  it("센 신호가 없으면 '신호 없음'과, 고른 날보다 앞의 마지막 신호를 쓴다", () => {
    const long = counted("EMA50 지지", "long"), short = counted("EMA200 저항", "short");
    const byDate = { "2026-02-03": [long], "2025-12-30": [long], "2026-01-31": [other], "2026-02-01": [], "2026-01-20": [short, long] };
    expect(lastSignalText(byDate, "2026-02-01")).toBe("마지막 신호는 1월 20일 롱·숏");   // 참고만 있는 날과 뒤의 날은 건너뛴다
    expect(lastSignalText(byDate, "2026-01-20")).toBe("마지막 신호는 2025년 12월 30일 롱");
    expect(lastSignalText(byDate, "2025-12-30")).toBeNull();
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} signalsByDate={byDate} />);
    expect(panel()).toHaveTextContent(/신호 없음마지막 신호는 1월 20일 롱·숏$/);
    rerender(<DailySignalPanel candle={{ ...candle, date: "2025-12-01" }} signals={[]} signalsByDate={byDate} />);
    expect(panel()).toHaveTextContent(/신호 없음$/);
  });

  it("고른 캔들이 없으면 안내만 보인다", () => {
    render(<DailySignalPanel candle={null} signals={[]} />);
    expect(screen.getByText(/캔들을 클릭하면/)).toBeInTheDocument();
    expect(screen.queryByTestId("daily-signal-panel")).toBeNull();
  });
});

// 실제 일봉(2026-12-24까지)과 저장된 존 3개로 받은 응답에서 잘라 둔 값(dailyPanelAnswers.json)
describe("정답 날짜", () => {
  const data = answers as unknown as DashboardResponse;
  const cross = "골든크로스 예고 (20/50) · 내일 83,437 위로 마감하면 발생 (+3.6%)";
  it.each([
    ["2026-12-24", "12월 24일 목요일역배열", 1, 0, ["롱 장악형 상승"], ["롱 주의 · 역배열", "더블바텀 만드는 중 / 저점 40,833 · 완성선 51,100"], []],
    ["2026-11-05", "11월 5일 목요일역배열", 0, 3, ["숏 장악형 하락", "숏 EMA50 돌파 실패", "숏 EMA200 하향 이탈"],
      ["숏 주의 · 장대양봉", "10-30 투매 소진 무효 · 76,326 아래로 마감"], []],
    ["2026-10-24", "10월 24일 토요일추세 없음", 1, 1, ["롱 EMA50 지지", "숏 존 81,181~82,278 하향 이탈"], ["더블탑 만드는 중 / 고점 87,396 · 완성선 79,800"], []],
    ["2026-12-20", "12월 20일 일요일역배열", 0, 0, [], [], []],
    ["2026-11-04", "11월 4일 수요일역배열", 1, 0, ["롱 EMA200 지지"], ["롱 주의 · 역배열", cross, "RSI2 눌림 종료 · 10-30 신호"], ["EMA50 위로 마감 · 3일 버티면 돌파"]],
    ["2026-11-15", "11월 15일 일요일역배열", 1, 0, ["롱 투매 소진 · 거래량 평소의 2.0배 (롱 금지 중에 뜬 신호)62,006 아래로 마감하면 무효"], ["롱 금지 · 역배열·장대음봉·지지 붕괴"], []],
    ["2026-12-03", "12월 3일 목요일역배열", 0, 0, [],
      ["11-21 투매 소진 무효 · 55,130 아래로 마감", "11-25, 11-29, 11-30 급락 저점 재방문 무효 · 55,130 아래로 마감"], []],
  ])("%s", (date, header, long, short, rows, notes, excluded) => {
    render(<DailySignalPanel candle={{ ...candle, date }} signals={data.signals[date] ?? []} signalsByDate={data.signals}
      trend={data.trend_by_date?.[date]} risk={data.risk_by_date?.[date]} doublePattern={data.double_pattern_by_date?.[date]}
      emaCrosses={data.ema_cross_by_date?.[date]} invalidated={data.invalidated_by_date?.[date]} rsi2End={data.rsi2_end_by_date?.[date]} />);
    expect(panel()).toHaveTextContent(new RegExp(`^${header}`));
    expect(sideCounts()).toEqual([`롱 신호 ${long}개`, `숏 신호 ${short}개`]);
    expect([countedRows(), noteRows(), excludedRows()]).toEqual([rows, notes, excluded]);
    if (date === "2026-12-20") expect(panel()).toHaveTextContent(/신호 없음마지막 신호는 12월 16일 롱$/);
  });
});
