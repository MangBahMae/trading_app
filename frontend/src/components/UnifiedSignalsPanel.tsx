import {
  unifiedSignalsTitle, type UnifiedContext, type UnifiedDirection, type UnifiedEvent, type UnifiedSignalsResponse,
} from "../api/unifiedSignals";
import styles from "./RapidDropPanel.module.css";
import layout from "./RiseResponsePanel.module.css";

const price = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 6 });
const slopePercent = new Intl.NumberFormat("ko-KR", { style: "percent", maximumFractionDigits: 3, signDisplay: "exceptZero" });
const groups = [["long", "롱 방향 근거"], ["short", "숏 방향 근거"], ["neutral", "기타 근거"]] as const;
const statuses = { new: "신규", maintained: "유지", ended: "종료" };
const sourceNames: Record<string, string> = {
  rapid_drop: "급락 대응", rise: "상승 대응", breakout: "돌파·재시험", double_bottom: "더블바텀",
  double_top: "더블탑", triple_bottom: "트리플바텀", triple_top: "트리플탑",
};
const stages = {
  watch: "관찰", structure: "구조 확인", long_candidate: "롱 후보", short_candidate: "숏 후보",
  long_exit: "기존 롱 종료 주의", invalidated: "무효", expired: "만료", none: "판단 없음", conflict: "충돌", unknown: "미확인",
};
const emaDirections = { up: "상승", down: "하락", flat: "보합", unknown: "방향 미확인" };
const emaPositions = { above: "종가가 선 위", below: "종가가 선 아래", at: "종가가 선과 일치", unknown: "종가 위치 미확인" };

function MarketContext({ context }: { context: UnifiedContext }) {
  const slope = (value: number | null) => value === null ? "미확인" : `${slopePercent.format(value)}/봉`;
  return <>
    {context.ema.map((ema) => <div key={ema.period}>EMA{ema.period} {ema.value === null ? "미확인"
      : `${price.format(ema.value)} · ${emaDirections[ema.direction]} · ${emaPositions[ema.position]}`}</div>)}
    <div>종가 로그 기울기 · 최근 {context.slope_bars}봉 {slope(context.slope_recent)} · 직전 {context.slope_bars}봉 {slope(context.slope_previous)}</div>
    <div>거래량 · 직전 {context.volume_bars}봉 평균 대비 {context.volume_ratio === null ? "미확인" : `${price.format(context.volume_ratio)}배`}</div>
    <div>캔들 모양 · {context.candle_shape ?? "해당 없음"}</div>
    {context.levels.map((level) => <div key={level}>{level}</div>)}
  </>;
}

function EventEvidence({ event }: { event: UnifiedEvent }) {
  return <li className={styles.signal} data-event-id={event.id}>
    <div>{event.label}</div>
    <div>{event.occurred_on} 발생 · {stages[event.stage]} · {statuses[event.status]}</div>
    {event.sources.length > 0 && <div>출처 · {event.sources.map((source) => sourceNames[source] ?? source).join(" · ")}</div>}
    {event.reference_price !== null && <div>기준 가격 {price.format(event.reference_price)}</div>}
    {event.invalidation && <div>무효 조건 · {event.invalidation}</div>}
    {event.valid_through && <div>유효 기한 {event.valid_through} 마감까지</div>}
    {event.evidence.map((line) => <div key={line}>{line}</div>)}
    <div className={styles.meta}>대표 사건 ID · {event.id}</div>
    {event.source_ids.length > 0 && <div className={styles.meta}>원본 사건 ID · {event.source_ids.join(" · ")}</div>}
    {event.related_ids.length > 0 && <div className={styles.meta}>연결 사건 ID · {event.related_ids.join(" · ")}</div>}
  </li>;
}

function Evidence({ data }: { data: UnifiedSignalsResponse }) {
  return <details className={styles.details}>
    <summary>판정 근거와 원본 사건</summary>
    <h4>시장 근거</h4>
    {data.market?.evidence.map((line) => <div key={line}>{line}</div>)}
    {data.context ? <MarketContext context={data.context} /> : <div>선택일 시장 지표 미확인</div>}
    {groups.map(([direction, title]) => {
      const events = data.signals.filter((event) => event.direction === direction);
      if (!events.length) return null;
      return <div key={direction}>
        <h4>{title}</h4>
        <ul aria-label={title} className={styles.list}>{events.map((event) => <EventEvidence key={event.id} event={event} />)}</ul>
      </div>;
    })}
    {data.decision.event_ids.length > 0 && <div className={styles.meta}>대표 판단 근거 ID · {data.decision.event_ids.join(" · ")}</div>}
  </details>;
}

function Summary({ data }: { data: UnifiedSignalsResponse }) {
  const { decision } = data;
  let candidate: UnifiedDirection | undefined;
  const isCandidate = decision.stage === "long_candidate" || decision.stage === "short_candidate";
  if (isCandidate) {
    const direction = decision.stage === "long_candidate" ? "long" : "short";
    // 시장이나 EMA 문구만으로 후보를 강조하지 않는다. 선택일의 실제 후보와 출처 ID가 함께 있어야 한다.
    if (decision.direction === direction && data.signals.some((event) =>
      event.stage === decision.stage && event.direction === direction && event.status !== "ended"
      && event.source_ids.length > 0 && decision.event_ids.includes(event.id))) candidate = direction;
  }
  const missingSource = isCandidate && !candidate;
  const warn = decision.stage === "conflict" || decision.stage === "long_exit";
  return <>
    <dl className={layout.outcomes}>
      <div><dt>시장 상태</dt><dd>{data.market?.label ?? "시장 상태 미확인"}</dd></div>
      <div><dt>대표 판단</dt>
        <dd className={styles.signalTitle} data-stage={missingSource ? "unknown" : decision.stage}
          data-direction={candidate ?? (warn ? "warning" : undefined)}>
          {missingSource ? "판단 보류 · 후보 원본 미확인" : decision.label}
        </dd>
      </div>
      <div><dt>주의</dt><dd className={data.cautions.length ? styles.caution : layout.secondary}>
        {data.cautions.join(" · ") || "해당 없음"}
      </dd></div>
    </dl>
    <Evidence data={data} />
  </>;
}

export default function UnifiedSignalsPanel({ data, loading, error }: {
  data: UnifiedSignalsResponse | null; loading: boolean; error: string | null;
}) {
  return <section className={styles.section} aria-labelledby="unified-signals-heading" data-date={data?.date}>
    <h3 id="unified-signals-heading">{unifiedSignalsTitle}</h3>
    {loading && <p role="status">선택한 일봉의 통합 요약을 불러오는 중…</p>}
    {error && <p role="alert" className={styles.warning}>{error}</p>}
    {data && (data.enabled ? <>
      {data.data_source === "synthetic_demo" && <p className={styles.synthetic}>합성 데이터 · 검증용</p>}
      <Summary data={data} />
      {data.warnings.map((message) => <p key={message} className={styles.warning}>{message}</p>)}
    </> : <p className={styles.note}>서버에서 통합 롱·숏 요약이 꺼져 있습니다.</p>)}
  </section>;
}
