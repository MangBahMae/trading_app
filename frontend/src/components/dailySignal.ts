import type { Direction, SignalItem } from "../types";

// 일봉 신호 패널의 문구와 고르기 규칙 (docs/signal-redesign-spec.md 2-8). 서버 문구는 바꾸지 않고 화면에서만 다듬는다.

export const SIDES: Direction[] = ["long", "short"];
export const SIDE_LABEL: Record<Direction, string> = { long: "롱", short: "숏" };

// 위험 단계와 무관하게 빠진 신호는 risk가 없다 - 문구 앞머리로 방향을 안다
// 급등락 구간이라 빠진 장악형, EMA50을 위로 넘은 첫날(ema50_breakout.py의 FIRST_DAY_PREFIX),
// 급락 뒤 바닥의 도지·망치형·역망치형(floor_candle.py의 TEXT_PREFIX)
const UNCOUNTED_PREFIXES: Record<Direction, string[]> = {
  long: ["장악형 상승", "EMA50 위로 마감", "바닥 "],
  short: ["장악형 하락"],
};

// "개수에서 뺀 신호": 위험·금지로 빠진 신호와 위 앞머리로 시작하는 참고
export const isExcluded = (s: SignalItem, side: Direction) =>
  s.direction === "reference" && (s.risk ? s.risk.side === side : UNCOUNTED_PREFIXES[side].some((prefix) => s.text.startsWith(prefix)));

// 금지 단계인데도 개수에 센 신호(투매 소진)
export const isForbiddenException = (s: SignalItem) => s.risk?.stage === "금지" && s.direction === s.risk.side;

// 방향은 앞의 화살표가 알려주므로 문구 끝의 " - 롱 신호" 같은 말은 뗀다
const DIRECTION_SUFFIX = / - (롱|숏|매수|매도) 신호$/;
export const signalText = (text: string) => text.replace(DIRECTION_SUFFIX, "");

const WEEKDAYS = ["일요일", "월요일", "화요일", "수요일", "목요일", "금요일", "토요일"];
const monthDay = (date: string) => `${Number(date.slice(5, 7))}월 ${Number(date.slice(8, 10))}일`;

// "12월 24일 목요일"
export const headerDate = (date: string) => `${monthDay(date)} ${WEEKDAYS[new Date(`${date}T00:00:00Z`).getUTCDay()]}`;

// "마지막 신호는 12월 16일 롱" - 고른 날보다 앞에서 센 신호가 있는 가장 가까운 날. 고른 날 뒤의 신호는 쓰지 않는다. 없으면 null.
export function lastSignalText(signalsByDate: Record<string, SignalItem[]>, date: string): string | null {
  let last: string | null = null;
  for (const [day, signals] of Object.entries(signalsByDate)) {
    if (day < date && (last === null || day > last) && signals.some((s) => s.direction !== "reference")) last = day;
  }
  if (last === null) return null;
  const sides = SIDES.filter((side) => signalsByDate[last].some((s) => s.direction === side));
  const year = last.slice(0, 4) === date.slice(0, 4) ? "" : `${last.slice(0, 4)}년 `;
  return `마지막 신호는 ${year}${monthDay(last)} ${sides.map((side) => SIDE_LABEL[side]).join("·")}`;
}
