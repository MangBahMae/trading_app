import type { ReactNode } from "react";
import type { Candle, Direction, EmaCross, MarketStateRow, RiskInfo, SignalItem, TrendName } from "../types";
import { headerDate, isExcluded, isForbiddenException, lastSignalText, SIDE_LABEL, SIDES, signalText } from "./dailySignal";
import { MarketStateBox } from "./SignalPanel";
import base from "./SignalPanel.module.css";
import styles from "./DailySignalPanel.module.css";

// 일봉 신호 패널 (docs/signal-redesign-spec.md 2-8). 위에서부터 날짜와 추세, 롱/숏 카드, 센 신호, 얇은 선 아래 회색 글씨.
// 누르지 않아도 모두 보인다. 주봉은 SignalPanel을 그대로 쓴다.

interface Props {
  candle: Candle | null;
  signals: SignalItem[];
  signalsByDate?: Record<string, SignalItem[]>;   // 모든 날짜의 신호 - 센 신호가 없는 날의 "마지막 신호는 …"에만 쓴다
  trend?: TrendName;
  emaCrosses?: EmaCross[];   // 골든/데드크로스 발생과 예고 - 개수와 위험 단계에 안 들어간다
  invalidated?: string[];    // 이날 무효선이 깨진 신호의 문구 - 반대 방향 신호가 아니고, 개수와 위험 단계에 안 들어간다
  rsi2End?: string;          // 이날 끝난 RSI2 눌림의 문구 - 신호가 아니고, 개수와 위험 단계에 안 들어간다
  risk?: Record<Direction, RiskInfo>;
  doublePattern?: Partial<Record<Direction, string>>;   // 더블바텀(롱)/더블탑(숏) 문구 - 롱/숏 개수에 안 들어간다
  marketState?: MarketStateRow | null;
  marketStateParams?: { n: number; k: number } | null;
  children?: ReactNode;   // 켜 둔 실험 기능 패널 - 맨 아래에 붙는다
}

const RISK_ALWAYS_LEVEL = 2;   // 위험(2)과 금지(3)는 그쪽에 아무것도 없어도 보여준다

const RING_RADIUS = 31;
const RING_LENGTH = 2 * Math.PI * RING_RADIUS;
const ARROW_POINTS: Record<Direction, string> = {
  long: "32,5 59,32 42,32 42,93 22,93 22,32 5,32",
  short: "32,93 59,66 42,66 42,5 22,5 22,66 5,66",
};

// 롱/숏 카드. 누르는 버튼이 아니다. 원은 그쪽 개수가 전체(롱 + 숏)에서 차지하는 만큼 칠한다.
function SideCard({ side, count, total }: { side: Direction; count: number; total: number }) {
  return (
    <div role="group" aria-label={`${SIDE_LABEL[side]} 신호 ${count}개`} className={styles.card} data-side={side} data-empty={count === 0}>
      <svg className={styles.bigArrow} width="64" height="98" viewBox="0 0 64 98" aria-hidden="true"><polygon points={ARROW_POINTS[side]} /></svg>
      <div className={styles.ring}>
        <svg width="68" height="68" viewBox="0 0 68 68" fill="none" aria-hidden="true">
          <circle className={styles.track} cx="34" cy="34" r={RING_RADIUS} />
          {count > 0 && (
            <circle className={styles.fill} data-testid={`ring-${side}`} cx="34" cy="34" r={RING_RADIUS} transform="rotate(-90 34 34)"
              strokeDasharray={`${(RING_LENGTH * count / total).toFixed(1)} ${RING_LENGTH.toFixed(1)}`} />
          )}
        </svg>
        <span>{SIDE_LABEL[side]}</span>
      </div>
      <div className={styles.cardText}>
        <div className={styles.cardTitle}>신호</div>
        <div className={styles.cardCount}>{count}개</div>
      </div>
    </div>
  );
}

function SideArrow({ side }: { side: Direction }) {
  return (
    <svg className={styles.arrow} data-side={side} role="img" aria-label={SIDE_LABEL[side]} width="14" height="14" viewBox="0 0 14 14">
      <path d={side === "long" ? "M7 13V2M2.5 6.5L7 2l4.5 4.5" : "M7 1v11M2.5 7.5L7 12l4.5-4.5"} />
    </svg>
  );
}

function CountedSignals({ signals }: { signals: SignalItem[] }) {
  return (
    <ul aria-label="센 신호" className={styles.counted}>
      {SIDES.flatMap((side) => signals.filter((s) => s.direction === side).map((s, i) => (
        <li key={`${side}${i}`} data-side={side}>
          <SideArrow side={side} />
          <div>
            {signalText(s.text)}{isForbiddenException(s) && ` (${SIDE_LABEL[side]} 금지 중에 뜬 신호)`}
            {s.near_zone === true && <span className={base.nearZoneBadge}>존 근처</span>}
            {s.invalidation && <div className={styles.invalidation}>{s.invalidation}</div>}
          </div>
        </li>
      )))}
    </ul>
  );
}

// 더블 패턴 문구는 첫 "·" 뒤를 다음 줄로 내린다
function PatternText({ text }: { text: string }) {
  const [name, ...rest] = text.split(" · ");
  return <p data-kind="pattern">{name}{rest.length > 0 && <><br />{rest.join(" · ")}</>}</p>;
}

// 얇은 선 아래 작은 회색 글씨. 해당하는 것만 이 순서로 보이고, 하나도 없으면 선도 없다.
function Notes({ signals, risk, doublePattern, emaCrosses = [], invalidated = [], rsi2End }: Pick<Props,
  "signals" | "risk" | "doublePattern" | "emaCrosses" | "invalidated" | "rsi2End">) {
  const excluded = SIDES.flatMap((side) => signals.filter((s) => isExcluded(s, side)));
  const riskSides = SIDES.filter((side) => {
    const level = risk?.[side].level ?? 0;
    return level >= RISK_ALWAYS_LEVEL
      || (level > 0 && (doublePattern?.[side] !== undefined || signals.some((s) => s.direction === side || isExcluded(s, side))));
  });
  const patterns = SIDES.flatMap((side) => doublePattern?.[side] ?? []);
  if (excluded.length + riskSides.length + patterns.length + emaCrosses.length + invalidated.length === 0 && !rsi2End) return null;
  return (
    <div role="group" aria-label="참고" className={styles.notes}>
      {riskSides.map((side) => (
        <p key={side} data-kind="risk">{SIDE_LABEL[side]} {risk![side].stage} · {risk![side].conditions.join("·")}</p>
      ))}
      {patterns.map((text) => <PatternText key={text} text={text} />)}
      {emaCrosses.map((cross) => <p key={cross.text} data-kind="cross">{cross.text}</p>)}
      {invalidated.map((text) => <p key={text} data-kind="invalidated">{text}</p>)}
      {rsi2End && <p data-kind="rsi2">{rsi2End}</p>}
      {excluded.length > 0 && (
        <div data-kind="excluded">
          <div className={styles.excludedTitle}>개수에서 뺀 신호</div>
          <ul aria-label="개수에서 뺀 신호">{excluded.map((s, i) => <li key={i}>{s.text}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export default function DailySignalPanel({ candle, signals, signalsByDate, trend, marketState = null, marketStateParams = null, children, ...notes }: Props) {
  if (!candle) {
    return <p className={`${base.empty} ${styles.unselected}`}>{"왼쪽 차트에서 캔들을 클릭하면\n그 날짜의 신호가 여기 표시됩니다."}</p>;
  }
  const counts = SIDES.map((side) => signals.filter((s) => s.direction === side).length);
  const total = counts[0] + counts[1];
  const last = total === 0 && signalsByDate ? lastSignalText(signalsByDate, candle.date) : null;
  return (
    <div data-testid="daily-signal-panel" data-date={candle.date}>
      <div className={styles.header}>
        <h2 title={candle.date}>{headerDate(candle.date)}</h2>
        <span>{trend === "없음" ? "추세 없음" : trend}</span>
      </div>
      <div className={styles.body}>
        <div className={styles.cards}>
          {SIDES.map((side, i) => <SideCard key={side} side={side} count={counts[i]} total={total} />)}
        </div>
        {total > 0 ? <CountedSignals signals={signals} /> : (
          <div className={styles.none}>신호 없음{last && <div className={styles.last}>{last}</div>}</div>
        )}
        <Notes signals={signals} {...notes} />
        {marketState && <div className={styles.extra}><MarketStateBox row={marketState} params={marketStateParams} /></div>}
        {children}
      </div>
    </div>
  );
}
