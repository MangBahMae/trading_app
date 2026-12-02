import type { BreakoutResponse } from "../api/breakoutRetest";
import { doubleTopTitle, type DoubleTopContext, type DoubleTopResponse, type DoubleTopSignal } from "../api/doubleTop";
import { priceDirections, type RiseResponse } from "../api/riseResponse";
import { StructureMarketEvidence } from "./ChartStructurePanel";
import styles from "./RapidDropPanel.module.css";

const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 6 });
const statuses = { new: "신규", maintained: "유지", ended: "종료" };

function visibleSource(id: string | null, date: string, rise: RiseResponse | null, breakout: BreakoutResponse | null) {
  if (!id) return null;
  if (breakout?.enabled && breakout.date === date
    && (breakout.events.some((e) => e.id === id) || breakout.active.some((e) => e.id === id))) return "돌파·재시험";
  if (rise?.enabled && rise.date === date
    && (rise.events.some((e) => e.id === id) || rise.details.lifecycle?.some((e) => e.id === id))) return "상승 대응";
  return null;
}

function TopDay({ signal, context, date, rise, breakout }: {
  signal: DoubleTopSignal; context: DoubleTopContext; date: string; rise: RiseResponse | null; breakout: BreakoutResponse | null;
}) {
  const { first_high: first, neckline, retry_high: retry, peak_failure: failure, long_exit: exit } = signal;
  const watch = signal.kind === "high_retry" || signal.kind === "high_retry_failed";
  const candidate = signal.kind === "neckline_retest_short";
  const source = visibleSource(signal.linked_event_id, date, rise, breakout);
  const exitSource = exit && visibleSource(exit.linked_event_id, date, rise, breakout);
  const cautions: string[] = [];
  if (watch) cautions.push(`넥라인 ${number.format(neckline.price)} 종가 이탈 전`);
  if (signal.kind === "double_top_confirmed") cautions.push(signal.retest_on ? "아래쪽 접촉 후 재하락 대기" : "아래쪽 저항 재시험 대기");
  if (signal.status !== "ended" && (context.price_direction === "up" || context.ema_regime === "bullish"
    || context.price_phase === "상승 추세 유지")) cautions.push("상승 추세 유지");
  const pending = signal.publication === "pending";
  return <>
    {watch && signal.after_surge && <p className={styles.note}>급등 후 고점 재시도</p>}
    {source ? <p className={styles.note}>같은 판단은 {source} 패널에 표시했습니다.</p>
      : <div className={styles.signalTitle} data-direction={candidate && !pending ? "short" : undefined}>
        <strong>{pending ? "숏 후보 연결 확인 보류" : signal.label}</strong>
        {!pending && <span className={styles.badge}>{signal.publication === "linked" && signal.status === "new" ? "연결" : statuses[signal.status]}</span>}
      </div>}
    {exit?.occurred_on === date && <p className={styles.caution}>{exitSource
      ? `기존 롱 종료 주의는 ${exitSource} 패널에 표시했습니다.` : exit.label}</p>}
    {cautions.length > 0 && <p className={styles.caution}>주의 · {cautions.join(" · ")}</p>}
    <details className={styles.details}>
      <summary>구조와 선택일 근거</summary>
      <div>첫 고점 {number.format(first.price)} · {first.date} 발생 · {first.confirmed_on} 확인</div>
      <div>중간 저점 {number.format(neckline.price)} · {neckline.date}</div>
      <div>재시도 고점 {number.format(retry.price)} · {retry.date}</div>
      {failure && <div>상승 대응의 고점 재시도 실패 · {failure.date} 확인 · {failure.retry_day} 재시도봉 저가 {number.format(failure.confirmation_below)} 이탈</div>}
      {signal.breakdown_on && <div>넥라인 이탈일 {signal.breakdown_on}</div>}
      {signal.retest_on && <div>아래쪽 재시험일 {signal.retest_on}</div>}
      <div>사건 발생 {signal.occurred_on} · 당시 종가 {number.format(signal.close)}</div>
      <div>무효 기준 · 종가 {number.format(signal.invalidation.price)} {signal.invalidation.comparison === "gt" ? "초과" : "이상"}</div>
      {signal.valid_through && <div>유효 기한 {signal.valid_through} 마감까지</div>}
      <StructureMarketEvidence context={context} phase={context.price_phase} />
      <div>가격 구조 · {priceDirections[context.price_direction]}</div>
      <div>급등 근거 · {context.surge_sources.join(" · ") || (context.surge_context ? "최근 급등" : "해당 없음")}</div>
      <div className={styles.meta}>사건 {signal.id}</div>
      {signal.linked_event_id && <div className={styles.meta}>연결 사건 {signal.linked_event_id}</div>}
    </details>
  </>;
}

export default function DoubleTopPanel({ data, loading, error, breakout, rise }: {
  data: DoubleTopResponse | null; loading: boolean; error: string | null; breakout: BreakoutResponse | null; rise: RiseResponse | null;
}) {
  return (
    <section className={styles.section} aria-labelledby="double-top-heading" data-date={data?.date}>
      <h3 id="double-top-heading">{doubleTopTitle}</h3>
      {loading && <p role="status">선택한 일봉의 고점 구조를 불러오는 중…</p>}
      {error && <p role="alert" className={styles.warning}>{error}</p>}
      {data && (data.enabled ? <>
        {data.data_source === "synthetic_demo" && <p className={styles.synthetic}>합성 데이터 · 검증용</p>}
        {data.signal && data.context
          ? <TopDay signal={data.signal} context={data.context} date={data.date} rise={rise} breakout={breakout} />
          : <p className={styles.note}>선택일에 추적 중인 고점 구조가 없습니다.</p>}
        {data.warnings.map((warning) => <p key={warning} className={styles.warning}>{warning}</p>)}
      </> : <p className={styles.note}>서버에서 고점 구조 실험이 꺼져 있습니다.</p>)}
    </section>
  );
}
