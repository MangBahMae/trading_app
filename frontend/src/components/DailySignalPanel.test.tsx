// 일봉 신호 패널(설계 문서 2-8): 추세 한 줄 + 롱/숏 개수, 누르면 그쪽 근거만 펼친다. props만으로 렌더하므로 백엔드가 필요 없다.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import DailySignalPanel from "./DailySignalPanel";
import type { Candle, Direction, EmaCross, RiskInfo, SignalItem } from "../types";

const candle: Candle = {
  date: "2026-02-01", open: 100, high: 110, low: 90, close: 105, volume: 1,
  ema9: null, ema20: null, ema50: null, ema200: null, rsi: null,
};
const none: RiskInfo = { level: 0, stage: "없음", conditions: [] };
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
// EMA50을 위로 넘은 첫날도 위험 단계와 무관하게 빠진다(롱에서 뺀 것)
const crossed: SignalItem = { text: "EMA50 위로 마감 · 3일 버티면 돌파", direction: "reference", risk: null };
const crossedWide: SignalItem = { text: "EMA50 위로 마감 · 이평선 5.0% 벌어짐", direction: "reference", risk: null };
// 급락 뒤 바닥의 캔들도 롱 쪽 괄호로만 보인다
const floor = (shape: string): SignalItem => ({ text: `바닥 ${shape}`, direction: "reference", risk: null });
const forbidden: SignalItem = { text: "도지 - 롱 금지", direction: "reference", risk: { side: "long", level: 3, stage: "금지", conditions: [] } };

const signals: SignalItem[] = [
  blocked("7.0% 하락 뒤 도지 - 롱 위험 (역배열·장대음봉)", "long"),
  counted("EMA50 지지", "long"),
  counted("3.2% 하락 뒤 도지", "long", { near_zone: true }),
  counted("EMA200 저항", "short"),
  surge.long,
  surge.short,
  { text: "다른 참고 신호", direction: "reference", risk: null },
];
const risk = { long: danger, short: none };
const button = (name: RegExp) => screen.getByRole("button", { name });
const evidence = () => screen.queryByRole("region", { name: /근거$/ });

describe("일봉 신호 패널", () => {
  it("처음에는 날짜, 추세, 롱/숏 개수만 보인다", () => {
    render(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} />);
    expect(screen.getByTestId("daily-signal-panel")).toHaveTextContent(/^신호2026-02-01현재 추세: 역배열롱 2 \(2\)·숏 1 \(1\)$/);
    expect(button(/롱/)).toHaveAttribute("aria-expanded", "false");
    expect(button(/숏/)).toHaveAttribute("aria-expanded", "false");
  });

  it("골든·데드크로스는 추세 바로 아래에 한 줄씩, 롱/숏을 안 눌러도 보인다. 개수에는 안 들어간다", () => {
    const crosses: EmaCross[] = [
      { kind: "golden", status: "crossed", price: null, text: "골든크로스 발생 (20/50)" },
      { kind: "dead", status: "notice", price: 63948.4, text: "데드크로스 예고 (50/200) · 내일 63,948 아래로 마감하면 발생 (-1.5%)" },
    ];
    const { rerender } = render(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} emaCrosses={crosses} />);
    const list = screen.getByRole("list", { name: "골든·데드크로스" });
    expect(within(list).getAllByRole("listitem").map((n) => [n.textContent, n.dataset.kind])).toEqual(crosses.map((c) => [c.text, c.kind]));
    expect(list.previousElementSibling).toHaveTextContent(/^현재 추세: 역배열$/);
    expect(evidence()).toBeNull();
    expect(button(/롱/)).toHaveTextContent(/^롱 2 \(2\)$/);
    expect(button(/숏/)).toHaveTextContent(/^숏 1 \(1\)$/);
    rerender(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} emaCrosses={[]} />);
    expect(screen.queryByRole("list", { name: "골든·데드크로스" })).toBeNull();
  });

  it("무효된 신호는 추세와 크로스 아래에 한 줄씩, 롱/숏을 안 눌러도 보인다. 개수와 괄호 숫자에는 안 들어간다", () => {
    const texts = ["06-10, 06-27 급락 저점 재방문 무효 · 59,131 아래로 마감", "06-29 급락 저점 재방문 무효 · 58,900 아래로 마감",
      "05-03 직전 고점 재방문 무효 · 79,486 위로 마감"];
    const cross: EmaCross = { kind: "golden", status: "crossed", price: null, text: "골든크로스 발생 (20/50)" };
    const { rerender } = render(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} emaCrosses={[cross]} invalidated={texts} />);
    const list = screen.getByRole("list", { name: "무효된 신호" });
    expect(within(list).getAllByRole("listitem").map((n) => n.textContent)).toEqual(texts);
    expect(list.previousElementSibling).toHaveTextContent(cross.text);
    expect(evidence()).toBeNull();
    expect(button(/롱/)).toHaveTextContent(/^롱 2 \(2\)$/);
    expect(button(/숏/)).toHaveTextContent(/^숏 1 \(1\)$/);
    rerender(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} />);
    expect(screen.queryByRole("list", { name: "무효된 신호" })).toBeNull();
  });

  it("RSI2 눌림 종료는 무효된 신호 아래에 한 줄로, 롱/숏을 안 눌러도 보인다. 개수와 괄호 숫자에는 안 들어간다", async () => {
    const text = "RSI2 눌림 종료 · 10-07 신호";
    const { rerender } = render(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} invalidated={["무효 문구"]} rsi2End={text} />);
    expect(screen.getByText(text).previousElementSibling).toBe(screen.getByRole("list", { name: "무효된 신호" }));
    expect(evidence()).toBeNull();
    expect(button(/롱/)).toHaveTextContent(/^롱 2 \(2\)$/);
    expect(button(/숏/)).toHaveTextContent(/^숏 1 \(1\)$/);
    await userEvent.click(button(/롱/));
    expect(evidence()).not.toHaveTextContent(text);
    rerender(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} />);
    expect(screen.queryByText(/RSI2 눌림 종료/)).toBeNull();
  });

  it("무효선은 펼친 근거에서 그 신호 아래에만 붙는다", async () => {
    render(<DailySignalPanel candle={candle} signals={[
      { ...climax("금지", 3), invalidation: "62,006 아래로 마감하면 무효" }, counted("EMA50 지지", "long", { invalidation: null }),
      counted("직전 고점 재방문 · 고점 87,396", "short", { invalidation: "87,396 위로 마감하면 무효" }), counted("EMA200 저항", "short"),
    ]} trend="역배열" risk={risk} />);
    expect(screen.queryByText(/무효/)).toBeNull();
    await userEvent.click(button(/롱/));
    const [first, second] = within(screen.getByRole("list", { name: "개수에 센 신호" })).getAllByRole("listitem");
    expect(first).toHaveTextContent(/^투매 소진 · 거래량 평소의 3\.1배 \(롱 금지 중에 뜬 신호\)\s*62,006 아래로 마감하면 무효$/);
    expect(first.lastElementChild).toHaveTextContent(/^62,006 아래로 마감하면 무효$/);
    expect(second).toHaveTextContent(/^EMA50 지지$/);
    await userEvent.click(button(/숏/));
    expect(within(screen.getByRole("list", { name: "개수에 센 신호" })).getAllByRole("listitem").map((n) => n.textContent))
      .toEqual(["직전 고점 재방문 · 고점 87,39687,396 위로 마감하면 무효", "EMA200 저항"]);
  });

  it("롱 근거는 위험 단계, 센 신호, 뺀 신호 순서이고 다른 참고와 숏은 없다", async () => {
    render(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} />);
    await userEvent.click(button(/롱/));
    expect(Array.from(evidence()!.querySelectorAll("p, li, :scope > div > div")).map((n) => n.textContent)).toEqual([
      "롱 위험 · 역배열·장대음봉", "EMA50 지지", "3.2% 하락 뒤 도지존 근처", "개수에서 뺀 신호",
      "7.0% 하락 뒤 도지 - 롱 위험 (역배열·장대음봉)", "장악형 상승 - 롱 신호 (급락 구간 - 카운트 제외)",
    ]);
  });

  it("괄호 숫자는 펼쳤을 때 '개수에서 뺀 신호' 목록의 개수에 더블 패턴 문구 1을 더한 값이다. 다른 참고는 안 센다", async () => {
    const other: SignalItem = { text: "다른 참고 신호", direction: "reference", risk: null };
    const pattern = { long: "더블바텀 만드는 중", short: "더블탑 완성" };
    const cases: [SignalItem[], typeof pattern | undefined, string, string][] = [
      [[blocked("망치형 - 숏 금지", "short"), blocked("장악형 하락 - 숏 신호 - 숏 금지", "short"), surge.short], undefined, "롱 0", "숏 0 (3)"],
      [[blocked("도지 - 롱 위험", "long"), counted("EMA50 지지", "long")], undefined, "롱 1 (1)", "숏 0"],
      [[surge.long, other], undefined, "롱 0 (1)", "숏 0"],
      [[surge.short, other], pattern, "롱 0 (1)", "숏 0 (2)"],
      [[crossed], undefined, "롱 0 (1)", "숏 0"],
      [[floor("도지")], undefined, "롱 0 (1)", "숏 0"],
      [[counted("급락 저점 재방문 · 저점 59,131", "long"), floor("역망치형"), crossed], pattern, "롱 1 (3)", "숏 0 (1)"],
      [[crossedWide, counted("EMA200 지지", "long"), counted("EMA20 첫 접촉 · 이평선 6.2% 벌어짐", "short")], pattern, "롱 1 (2)", "숏 1 (1)"],
      [[counted("EMA50 돌파 · 3일 연속 위에서 마감", "long"), counted("EMA50 돌파 실패", "short")], undefined, "롱 1", "숏 1"],
    ];
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} />);
    for (const [items, doublePattern, ...labels] of cases) {
      rerender(<DailySignalPanel candle={candle} signals={items} doublePattern={doublePattern} />);
      for (const [name, label] of [[/^롱/, labels[0]], [/^숏/, labels[1]]] as const) {
        expect(button(name).textContent).toBe(label);
        await userEvent.click(button(name));
        const list = screen.queryByRole("list", { name: "개수에서 뺀 신호" });
        const shown = (list ? within(list).getAllByRole("listitem").length : 0) + Number(/더블(바텀|탑)/.test(evidence()!.textContent!));
        expect(shown).toBe(Number(/\((\d+)\)/.exec(label)?.[1] ?? 0));
      }
    }
  });

  it("EMA50을 넘은 첫날은 롱을 펼쳤을 때만 '개수에서 뺀 신호'에 보인다", async () => {
    render(<DailySignalPanel candle={candle} signals={[crossedWide]} />);
    await userEvent.click(button(/^롱/));
    const list = screen.getByRole("list", { name: "개수에서 뺀 신호" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([crossedWide.text]);
    await userEvent.click(button(/^숏/));
    expect(screen.queryByText(crossedWide.text)).toBeNull();
  });

  it.each(["도지", "망치형", "역망치형"])("바닥 %s는 롱을 펼쳤을 때만 '개수에서 뺀 신호'에 보인다", async (shape) => {
    render(<DailySignalPanel candle={candle} signals={[floor(shape)]} />);
    expect(button(/^롱/)).toHaveTextContent(/^롱 0 \(1\)$/);
    await userEvent.click(button(/^롱/));
    const list = screen.getByRole("list", { name: "개수에서 뺀 신호" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([`바닥 ${shape}`]);
    await userEvent.click(button(/^숏/));
    expect(screen.queryByText(`바닥 ${shape}`)).toBeNull();
  });

  it("버튼에는 이름 없이 숫자만 붙이고, 0이면 괄호가 없다. '금지 중'이 있으면 그 뒤에 붙인다", () => {
    const exception = climax("금지", 3);
    const making = "더블바텀 만드는 중 · 저점 40,833 · 완성선 51,100", done = "더블바텀 완성 · 완성선 51,100";
    const cases: [SignalItem[], Partial<Record<Direction, string>> | undefined, string, string][] = [
      [[], undefined, "롱 0", "숏 0"],
      [[], {}, "롱 0", "숏 0"],
      [[], { short: "더블탑 만드는 중 · 고점 87,000 · 완성선 80,000" }, "롱 0", "숏 0 (1)"],
      [[], { long: making, short: "더블탑 완성 · 완성선 80,000" }, "롱 0 (1)", "숏 0 (1)"],   // 만드는 중과 완성이 같다
      [[counted("EMA50 지지", "long")], { long: done }, "롱 1 (1)", "숏 0"],               // 롱/숏 개수에는 안 들어간다
      [[counted("EMA50 저항", "short"), blocked("도지 - 숏 위험", "short")], { short: "더블탑 완성" }, "롱 0", "숏 1 (2)"],
      [[exception], { long: making }, "롱 1 (금지 중 · 1)", "숏 0"],
      [[exception, forbidden, surge.long], { long: done, short: "더블탑 완성" }, "롱 1 (금지 중 · 3)", "숏 0 (1)"],
    ];
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} />);
    for (const [items, doublePattern, long, short] of cases) {
      rerender(<DailySignalPanel candle={candle} signals={items} doublePattern={doublePattern} />);
      expect([button(/^롱/).textContent, button(/^숏/).textContent]).toEqual([long, short]);
    }
  });

  it("한 번에 하나만 펼치고, 다시 누르면 접힌다. 숏 쪽은 숏 근거만", async () => {
    render(<DailySignalPanel candle={candle} signals={signals} trend="역배열" risk={risk} />);
    await userEvent.click(button(/롱/));
    await userEvent.click(button(/숏/));
    expect(button(/롱/)).toHaveAttribute("aria-expanded", "false");
    expect(button(/숏/)).toHaveAttribute("aria-expanded", "true");
    expect(within(evidence()!).getAllByRole("listitem").map((n) => n.textContent)).toEqual([
      "EMA200 저항", "장악형 하락 - 숏 신호 (시세분출 구간 - 카운트 제외)",
    ]);
    expect(evidence()).not.toHaveTextContent("숏 없음");   // 0단계면 위험 줄이 없다
    await userEvent.click(button(/숏/));
    expect(evidence()).toBeNull();
  });

  it("다른 날짜를 골라도 펼친 쪽이 유지되고 내용만 바뀐다. 새로 열면 접혀 있다", async () => {
    const { rerender, unmount } = render(<DailySignalPanel candle={candle} signals={signals} risk={risk} />);
    await userEvent.click(button(/롱/));
    rerender(<DailySignalPanel candle={{ ...candle }} signals={[...signals]} risk={risk} />);
    expect(evidence()).not.toBeNull();
    const next = [counted("EMA200 지지", "long"), counted("EMA50 저항", "short")];
    rerender(<DailySignalPanel candle={{ ...candle, date: "2026-02-02" }} signals={next} risk={{ long: none, short: none }} />);
    expect(button(/롱/)).toHaveAttribute("aria-expanded", "true");
    expect(button(/숏/)).toHaveAttribute("aria-expanded", "false");
    expect(evidence()).toHaveTextContent(/^EMA200 지지$/);
    rerender(<DailySignalPanel candle={null} signals={[]} />);          // 선택이 잠깐 비어도 유지
    rerender(<DailySignalPanel candle={candle} signals={next} />);
    expect(evidence()).toHaveAccessibleName("롱 근거");
    await userEvent.click(button(/롱/));                                 // 같은 버튼을 다시 누르면 접힌다
    expect(evidence()).toBeNull();
    await userEvent.click(button(/롱/));
    unmount();
    render(<DailySignalPanel candle={candle} signals={next} />);
    expect(evidence()).toBeNull();
  });

  it("0개여도 누를 수 있고, 보여줄 게 없으면 '신호 없음'", async () => {
    render(<DailySignalPanel candle={candle} signals={[]} trend="없음" risk={{ long: none, short: danger }} />);
    await userEvent.click(button(/롱 0/));
    expect(evidence()).toHaveTextContent(/^신호 없음$/);
    await userEvent.click(button(/숏 0/));   // 위험 단계 줄이 있으면 보여줄 게 있는 것이다
    expect(evidence()).toHaveTextContent(/^숏 위험 · 역배열·장대음봉$/);
  });

  it("금지 단계에서도 센 신호가 있는 쪽 버튼에만 '금지 중'을 붙이고, 안 센 개수와는 괄호 하나로 합친다", () => {
    const exception = climax("금지", 3);
    const { rerender } = render(<DailySignalPanel candle={candle} signals={[]} />);
    const cases: [SignalItem[], string][] = [
      [[exception], "롱 1 (금지 중)"],
      [[exception, forbidden], "롱 1 (금지 중 · 1)"],
      [[forbidden, forbidden], "롱 0 (2)"],                         // 금지 단계여도 센 신호가 없다
      [[climax("위험", 2)], "롱 1"],
      [[climax("위험", 2), blocked("도지 - 롱 위험", "long")], "롱 1 (1)"],
    ];
    for (const [items, label] of cases) {
      rerender(<DailySignalPanel candle={candle} signals={items} />);
      expect(button(/롱/).textContent).toBe(label);
      expect(button(/숏/).textContent).toBe("숏 0");
    }
  });

  it("금지 단계에서도 센 신호의 근거에만 '(롱 금지 중에 뜬 신호)'를 붙인다", async () => {
    const items = () => within(evidence()!).getAllByRole("listitem").map((n) => n.textContent);
    const { rerender } = render(<DailySignalPanel candle={candle}
      signals={[climax("금지", 3), forbidden]} />);
    await userEvent.click(button(/롱 1/));
    expect(items()).toEqual(["투매 소진 · 거래량 평소의 3.1배 (롱 금지 중에 뜬 신호)", "도지 - 롱 금지"]);
    rerender(<DailySignalPanel candle={candle} signals={[climax("위험", 2)]} />);
    expect(items()).toEqual(["투매 소진 · 거래량 평소의 3.1배"]);
  });

  it("더블 패턴 문구는 센 신호 바로 아래에 자기 방향에만 나오고 개수는 그대로다", async () => {
    const pattern = { long: "더블바텀 만드는 중 · 저점 40,833 · 완성선 51,100", short: "더블탑 완성 · 완성선 90,000" };
    const { rerender } = render(<DailySignalPanel candle={candle} signals={signals} risk={risk} doublePattern={pattern} />);
    await userEvent.click(button(/롱 2/));
    const rows = Array.from(evidence()!.querySelectorAll("p, li, :scope > div > div")).map((n) => n.textContent);
    expect(rows.slice(2, 5)).toEqual(["3.2% 하락 뒤 도지존 근처", pattern.long, "개수에서 뺀 신호"]);
    expect(evidence()).not.toHaveTextContent("더블탑");
    rerender(<DailySignalPanel candle={candle} signals={[]} doublePattern={{ short: pattern.short }} />);
    expect(evidence()).toHaveTextContent(/^신호 없음$/);
    await userEvent.click(button(/숏 0/));
    expect(evidence()).toHaveTextContent(/^더블탑 완성 · 완성선 90,000$/);
  });

  it("키보드(Tab, Enter, Space)로도 펼치고 접는다", async () => {
    const user = userEvent.setup();
    render(<DailySignalPanel candle={candle} signals={signals} risk={risk} />);
    await user.tab();
    expect(button(/롱/)).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(evidence()).toHaveAccessibleName("롱 근거");
    await user.tab();
    await user.keyboard(" ");
    expect(evidence()).toHaveAccessibleName("숏 근거");
    await user.keyboard(" ");
    expect(evidence()).toBeNull();
  });
});
