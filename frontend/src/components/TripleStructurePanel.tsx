import { Fragment } from "react";
import { priceDirections } from "../api/riseResponse";
import { tripleStructureTitle, type TripleContext, type TripleSignal, type TripleStructureResponse } from "../api/tripleStructure";
import { StructureMarketEvidence } from "./ChartStructurePanel";
import { visibleStructureSources, type StructureSourcePanels } from "./structureSources";
import styles from "./RapidDropPanel.module.css";

const price = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 6 });
const slopePercent = new Intl.NumberFormat("ko-KR", { style: "percent", maximumFractionDigits: 3, signDisplay: "exceptZero" });
const statusLabels = { new: "신규", maintained: "유지", ended: "종료" };
const comparisons = { lt: "미만", gt: "초과", gte: "이상" };
const ordinals = ["첫 번째", "두 번째", "세 번째"];

function TripleDay({ signal, context, date, sources }: {
  signal: TripleSignal; context: TripleContext; date: string; sources: Map<string, string>;
}) {
  const bottom = signal.pattern === "triple_bottom";
  const pattern = bottom ? "트리플바텀" : "트리플탑";
  const watch = signal.kind === "watch";
  const candidate = signal.kind === "candidate";
  const pending = signal.publication === "pending";
  const source = signal.linked_event_id && sources.get(signal.linked_event_id);
  const side = bottom ? "롱" : "숏";
  const linkedStage = {
    watch: `${side} 관찰`, confirmed: "구조 확인", candidate: `${side} 후보`,
    broken: "구조 실패", false_break: bottom ? "돌파 실패" : "이탈 실패",
    invalidated: `${side} 후보 무효`, expired: "만료",
  }[signal.kind];
  const exit = signal.long_exit;
  const exitSource = exit && sources.get(exit.linked_event_id ?? exit.id);
  const cautions: string[] = [];
  if (watch) cautions.push(`넥라인 ${price.format(signal.neckline.price)} 종가 ${bottom ? "돌파" : "이탈"} 전`);
  if (signal.kind === "confirmed") {
    if (bottom) cautions.push("넥라인 지지 재시험 대기");
    else cautions.push(signal.retest_on ? "아래쪽 접촉 후 재하락 대기" : "넥라인 저항 재시험 대기");
  }
  if (signal.status !== "ended") {
    if (bottom && context.price_direction === "down") cautions.push("하락 추세 유지");
    if (!bottom && context.price_direction === "up") cautions.push("상승 추세 유지");
    if (bottom && context.ema_regime === "bearish") cautions.push("EMA 역배열");
    if (!bottom && context.ema_regime === "bullish") cautions.push("EMA 정배열");
  }
  return <article className={styles.signal} aria-label={pattern}>
    {watch && bottom && signal.after_drop && <p className={styles.note}>급락 후 저점 재시도</p>}
    {watch && !bottom && signal.after_surge && <p className={styles.note}>급등 후 고점 재시도</p>}
    {source ? <p className={styles.note}>{pattern} {linkedStage} · 같은 판단은 {source} 패널에 표시했습니다.</p> :
      <div className={styles.signalTitle} data-direction={candidate && !pending ? (bottom ? "long" : "short") : undefined}>
        <strong>{pending && candidate ? `${pattern} 후보 연결 확인 보류` : signal.label}</strong>
        {pending ? !candidate && <span className={styles.badge}>연결 확인 보류</span> :
          <span className={styles.badge}>{signal.publication === "linked" && signal.status === "new"
            ? "연결" : statusLabels[signal.status]}</span>}
      </div>}
    {exit?.occurred_on === date && <p className={styles.caution}>
      {exitSource ? `기존 롱 종료 주의는 ${exitSource} 패널에 표시했습니다.` : exit.label}
    </p>}
    {cautions.length > 0 && <p className={styles.caution}>주의 · {cautions.join(" · ")}</p>}
    <details className={styles.details}>
      <summary>{pattern} 가격과 발생일</summary>
      {signal.tests.map((point, index) => <Fragment key={point.date}>
        <div>{ordinals[index]} {bottom ? "저점" : "고점"} {price.format(point.price)} · {point.date}
          {index === 0 && ` 발생 · ${signal.tests[0].confirmed_on} 확인`}</div>
        {signal.turns[index] && <div>{ordinals[index]} {bottom ? "반등 고점" : "하락 저점"} {price.format(signal.turns[index].price)} · {signal.turns[index].date}</div>}
      </Fragment>)}
      <div>기준 넥라인 {price.format(signal.neckline.price)} · {signal.neckline.date}</div>
      {signal.breakout_on && <div>넥라인 {bottom ? "돌파일" : "이탈일"} {signal.breakout_on}</div>}
      {signal.retest_on && <div>넥라인 재시험일 {signal.retest_on}</div>}
      <div>사건 발생 {signal.occurred_on} · 당시 종가 {price.format(signal.close)}</div>
      <div>무효 기준 · 종가 {price.format(signal.invalidation.price)} {comparisons[signal.invalidation.comparison]}</div>
      {signal.valid_through && <div>유효 기한 {signal.valid_through} 마감까지</div>}
      <div className={styles.meta}>사건 {signal.id}</div>
      {signal.linked_event_id && <div className={styles.meta}>같은 판단의 원본 사건 {signal.linked_event_id}</div>}
      {signal.related_event_ids.filter((id) => id !== signal.linked_event_id)
        .map((id) => <div key={id} className={styles.meta}>관련 사건 {id}</div>)}
    </details>
  </article>;
}

function MarketEvidence({ context }: { context: TripleContext }) {
  const slope = (value: number | null) => value === null ? "미확인" : `${slopePercent.format(value)}/봉`;
  return <details className={styles.details}>
    <summary>선택일 시장 근거</summary>
    <StructureMarketEvidence context={context} phase={context.price_phase} />
    <div>가격 구조 · {priceDirections[context.price_direction]}</div>
    <div>급등 근거 · {context.surge_sources.join(" · ") || (context.surge_context ? "최근 급등" : "해당 없음")}</div>
    <div>종가 로그 기울기 · 최근 {context.slope_bars}봉 {slope(context.slope_recent)} · 직전 {context.slope_bars}봉 {slope(context.slope_previous)}</div>
  </details>;
}

export default function TripleStructurePanel({ data, loading, error, ...panels }: StructureSourcePanels & {
  data: TripleStructureResponse | null; loading: boolean; error: string | null;
}) {
  const context = data?.context;
  const sources = visibleStructureSources(data?.date ?? "", panels);
  return <section className={styles.section} aria-labelledby="triple-structure-heading" data-date={data?.date}>
    <h3 id="triple-structure-heading">{tripleStructureTitle}</h3>
    {loading && <p role="status">선택한 일봉의 트리플 구조를 불러오는 중…</p>}
    {error && <p role="alert" className={styles.warning}>{error}</p>}
    {data && (data.enabled ? <>
      {data.data_source === "synthetic_demo" && <p className={styles.synthetic}>합성 데이터 · 검증용</p>}
      {data.signals.length > 0 && context ? <>
        {data.signals.map((signal) => <TripleDay key={signal.structure_id} signal={signal} date={data.date}
          context={context} sources={sources} />)}
        <MarketEvidence context={context} />
      </> : <p className={styles.note}>선택일에 추적 중인 트리플 구조가 없습니다.</p>}
      {data.warnings.map((warning) => <p key={warning} className={styles.warning}>{warning}</p>)}
    </> : <p className={styles.note}>서버에서 트리플 구조 실험이 꺼져 있습니다.</p>)}
  </section>;
}
