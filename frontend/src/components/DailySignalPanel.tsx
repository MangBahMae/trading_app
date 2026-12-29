import { type ReactNode, useId, useState } from "react";
import type { Candle, Direction, EmaCross, MarketStateRow, RiskInfo, SignalItem, TrendName } from "../types";
import { MarketStateBox } from "./SignalPanel";
import base from "./SignalPanel.module.css";
import styles from "./DailySignalPanel.module.css";

// 일봉 신호 패널 (docs/signal-redesign-spec.md 2-8). 기본 화면은 추세 한 줄(골든/데드크로스나 무효된 신호, RSI2 눌림 종료가 있으면
// 그 아래 한 줄씩)과 롱/숏 개수뿐이고, 누른 쪽의 근거만 펼친다.
// 주봉은 SignalPanel을 그대로 쓴다.

interface Props {
  candle: Candle | null;
  signals: SignalItem[];
  trend?: TrendName;
  emaCrosses?: EmaCross[];   // 골든/데드크로스 발생과 예고 - 개수와 위험 단계에 안 들어간다
  invalidated?: string[];    // 이날 무효선이 깨진 신호의 문구 - 반대 방향 신호가 아니고, 개수와 위험 단계에 안 들어간다
  rsi2End?: string;          // 이날 끝난 RSI2 눌림의 문구 - 신호가 아니고, 개수와 괄호 숫자, 위험 단계에 안 들어간다
  risk?: Record<Direction, RiskInfo>;
  doublePattern?: Partial<Record<Direction, string>>;   // 더블바텀(롱)/더블탑(숏) 문구 - 롱/숏 개수에 안 들어가고, 버튼 괄호의 숫자에 1로 들어간다
  marketState?: MarketStateRow | null;
  marketStateParams?: { n: number; k: number } | null;
  children?: ReactNode;   // 켜 둔 실험 기능 패널 - 기본 화면 아래에 붙는다
}

const SIDES: Direction[] = ["long", "short"];
const SIDE_LABEL: Record<Direction, string> = { long: "롱", short: "숏" };
// 위험 단계와 무관하게 빠진 신호는 risk가 없다 - 문구 앞머리로 방향을 안다
// 급등락 구간이라 빠진 장악형, EMA50을 위로 넘은 첫날(ema50_breakout.py의 FIRST_DAY_PREFIX),
// 급락 뒤 바닥의 도지·망치형·역망치형(floor_candle.py의 TEXT_PREFIX)
const UNCOUNTED_PREFIXES: Record<Direction, string[]> = {
  long: ["장악형 상승", "EMA50 위로 마감", "바닥 "],
  short: ["장악형 하락"],
};

// 펼친 근거의 "개수에서 뺀 신호": 위험·금지로 빠진 신호와 위 앞머리로 시작하는 참고
const isExcluded = (s: SignalItem, side: Direction) =>
  s.direction === "reference" && (s.risk ? s.risk.side === side : UNCOUNTED_PREFIXES[side].some((prefix) => s.text.startsWith(prefix)));

// 금지 단계인데도 개수에 센 신호(투매 소진). 화면에만 덧붙이고 서버 문구는 그대로다.
const isForbiddenException = (s: SignalItem) => s.risk?.stage === "금지" && s.direction === s.risk.side;

// 버튼 숫자 뒤에 붙는 말: "(2)", "(금지 중)", "(금지 중 · 1)". 누르지 않아도 개수에 안 센 내용이 있다는 걸 알린다.
// 숫자 = "개수에서 뺀 신호" 목록의 개수 + 더블 패턴 문구가 있으면 1. 붙일 게 없으면 빈 문자열.
function countNote(signals: SignalItem[], side: Direction, pattern?: string): string {
  const uncounted = signals.filter((s) => isExcluded(s, side)).length + (pattern ? 1 : 0);
  const notes = [
    signals.some((s) => s.direction === side && isForbiddenException(s)) && "금지 중",
    uncounted,   // 0이면 아래에서 빠진다
  ].filter(Boolean);
  return notes.length > 0 ? `(${notes.join(" · ")})` : "";
}

function Evidence({ id, side, signals, risk, pattern }: {
  id: string; side: Direction; signals: SignalItem[]; risk?: RiskInfo; pattern?: string;
}) {
  const counted = signals.filter((s) => s.direction === side);
  const excluded = signals.filter((s) => isExcluded(s, side));
  const hasRisk = risk !== undefined && risk.level >= 1;
  const nothing = !hasRisk && !pattern && counted.length + excluded.length === 0;

  return (
    <div id={id} role="region" aria-label={`${SIDE_LABEL[side]} 근거`} className={styles.evidence} data-side={side}>
      {nothing && <p className={styles.empty}>신호 없음</p>}
      {hasRisk && (
        <p className={styles.risk} data-level={risk.level}>
          {SIDE_LABEL[side]} {risk.stage} · {risk.conditions.join("·")}
        </p>
      )}
      {counted.length > 0 && (
        <ul aria-label="개수에 센 신호" className={styles.counted}>
          {counted.map((s, i) => (
            <li key={i}>
              {s.text}{isForbiddenException(s) && ` (${SIDE_LABEL[side]} 금지 중에 뜬 신호)`}{s.near_zone === true && <span className={base.nearZoneBadge}>존 근처</span>}
              {s.invalidation && <div className={styles.invalidation}>{s.invalidation}</div>}
            </li>
          ))}
        </ul>
      )}
      {pattern && <p className={styles.pattern}>{pattern}</p>}
      {excluded.length > 0 && (
        <div className={styles.muted}>
          <div className={styles.mutedTitle}>개수에서 뺀 신호</div>
          <ul aria-label="개수에서 뺀 신호">{excluded.map((s, i) => <li key={i}>{s.text}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

function SignalCounts({ signals, risk, doublePattern, open, setOpen }: Pick<Props, "signals" | "risk" | "doublePattern"> & {
  open: Direction | null; setOpen: (side: Direction | null) => void;
}) {
  const evidenceId = useId();
  return (
    <>
      <div className={styles.counts}>
        {SIDES.map((side, i) => {
          const note = countNote(signals, side, doublePattern?.[side]);
          return (
            <span key={side} className={styles.countCell}>
              {i > 0 && <span className={styles.dot} aria-hidden="true">·</span>}
              <button
                type="button"
                className={styles.count}
                data-side={side}
                aria-expanded={open === side}
                aria-controls={open === side ? evidenceId : undefined}
                onClick={() => setOpen(open === side ? null : side)}
              >
                <span className={styles.number}>{SIDE_LABEL[side]} {signals.filter((s) => s.direction === side).length}</span>
                {note && <> <span className={styles.note}>{note}</span></>}
              </button>
            </span>
          );
        })}
      </div>
      {open && <Evidence id={evidenceId} side={open} signals={signals} risk={risk?.[open]} pattern={doublePattern?.[open]} />}
    </>
  );
}

export default function DailySignalPanel({ candle, signals, trend, emaCrosses = [], invalidated = [], rsi2End, risk, doublePattern, marketState = null, marketStateParams = null, children }: Props) {
  // 펼친 쪽. 다른 날짜를 골라도 유지하고, 저장하지 않으므로 새로고침하면 접힌 상태로 시작한다.
  const [open, setOpen] = useState<Direction | null>(null);
  if (!candle) {
    return (
      <div className={base.panel}>
        <h2>신호</h2>
        <p className={base.empty}>{"왼쪽 차트에서 캔들을 클릭하면\n그 날짜의 신호가 여기 표시됩니다."}</p>
      </div>
    );
  }
  return (
    <div className={base.panel} data-testid="daily-signal-panel">
      <h2>신호</h2>
      <div><strong>{candle.date}</strong></div>
      <div className={styles.trend}>현재 추세: <strong>{trend ?? "-"}</strong></div>
      {emaCrosses.length > 0 && (
        <ul aria-label="골든·데드크로스" className={styles.crosses}>
          {emaCrosses.map((cross) => <li key={cross.text} data-kind={cross.kind}>{cross.text}</li>)}
        </ul>
      )}
      {invalidated.length > 0 && (
        <ul aria-label="무효된 신호" className={styles.invalidated}>{invalidated.map((text) => <li key={text}>{text}</li>)}</ul>
      )}
      {rsi2End && <p className={styles.rsi2End}>{rsi2End}</p>}
      <SignalCounts signals={signals} risk={risk} doublePattern={doublePattern} open={open} setOpen={setOpen} />
      {marketState && <div className={styles.extra}><MarketStateBox row={marketState} params={marketStateParams} /></div>}
      {children}
    </div>
  );
}
