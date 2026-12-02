import type { BreakoutResponse } from "../api/breakoutRetest";
import type { RiseResponse } from "../api/riseResponse";
import { chartStructureTitle, getChartStructure, type StructureContext, type StructureSignal } from "../api/chartStructure";
import { useDayExperiment } from "../hooks/useDayExperiment";
import type { DashboardResponse } from "../types";
import styles from "./RapidDropPanel.module.css";

const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 6 });
const emaNames = { bullish: "정배열", bearish: "역배열", convergence: "수렴", mixed: "혼조" };
const dropNames = { sharp_drop: "급락 중", post_drop: "급락 후 관찰", normal: "일반", insufficient: "속도 자료 부족" };
const statusNames = { new: "신규", maintained: "유지", ended: "종료" };

export function StructureMarketEvidence({ context, phase }: { context: StructureContext; phase: string }) {
  return <>
    <div className={styles.note}>선택일 시장 · {context.market}</div>
    <div>EMA9·20·50 {context.ema_regime ? emaNames[context.ema_regime] : "미확인"} · {phase}</div>
    <div>캔들 모양 · {context.candle_shape ?? "해당 없음"}</div>
    <div>거래량 · 직전 {context.volume_bars}봉 평균 대비 {context.volume_ratio === null
      ? "미확인" : `${number.format(context.volume_ratio)}배`}</div>
  </>;
}

function StructureDetails({ signal, context }: { signal: StructureSignal; context: StructureContext }) {
  const { first_low: first, neckline, retry_low: retry } = signal;
  return (
    <details className={styles.details}>
      <summary>구조와 선택일 근거</summary>
      <div>첫 저점 {number.format(first.price)} · {first.date} 발생 · {first.confirmed_on} 확인</div>
      <div>중간 고점 {number.format(neckline.price)} · {neckline.date}</div>
      <div>재시도 저점 {number.format(retry.price)} · {retry.date}</div>
      {signal.breakout_on && <div>넥라인 돌파일 {signal.breakout_on}</div>}
      <div>사건 발생 {signal.occurred_on} · 당시 종가 {number.format(signal.close)}</div>
      <div>무효 기준 · 종가 {number.format(signal.invalid_below)} 미만</div>
      {signal.valid_through && <div>유효 기한 {signal.valid_through} 마감까지</div>}
      <StructureMarketEvidence context={context} phase={dropNames[context.drop_phase]} />
      <div className={styles.meta}>사건 {signal.id}</div>
      {signal.linked_event_id && <div className={styles.meta}>연결 사건 {signal.linked_event_id}</div>}
    </details>
  );
}

function StructureDay({ signal, context, sharedNotice }: {
  signal: StructureSignal; context: StructureContext; sharedNotice: string | null;
}) {
  const cautions: string[] = [];
  if (signal.kind === "low_retry") cautions.push(`넥라인 ${number.format(signal.neckline.price)} 종가 돌파 전`);
  if (signal.kind === "double_bottom_confirmed") cautions.push("넥라인 재시험 대기");
  if (signal.status !== "ended") {
    if (context.price_direction === "down" || context.ema_regime === "bearish") cautions.push("하락 추세 주의");
    if (context.accelerating) cautions.push("급락 가속 중");
  }
  return <>
    {signal.after_drop && <p className={styles.note}>급락 후 저점 재시도</p>}
    {sharedNotice ? <p className={styles.note}>{sharedNotice}</p> :
      <div className={styles.signalTitle} data-direction={signal.kind === "neckline_retest" ? "long" : undefined}>
        <strong>{signal.label}</strong>
        <span className={styles.badge}>{signal.publication === "pending" ? "연결 확인 보류" : statusNames[signal.status]}</span>
      </div>}
    {cautions.length > 0 && <p className={styles.caution}>주의 · {cautions.join(" · ")}</p>}
    <StructureDetails signal={signal} context={context} />
  </>;
}

export default function ChartStructurePanel({ date, revision, breakout, rise }: {
  date: string; revision: DashboardResponse | null; breakout: BreakoutResponse | null; rise: RiseResponse | null;
}) {
  const { data, loading, error } = useDayExperiment(getChartStructure, date, revision);
  const linked = data?.signal?.linked_event_id;
  let sharedNotice = null;
  if (linked && breakout?.enabled && breakout.date === date
    && (breakout.events.some((e) => e.id === linked) || breakout.active.some((e) => e.id === linked))) {
    sharedNotice = "같은 넥라인 판단은 돌파·재시험 패널에 표시했습니다.";
  } else if (linked && rise?.enabled && rise.date === date && rise.events.some((e) => e.id === linked)) {
    sharedNotice = "구조 실패 · 같은 저점 이탈은 상승 대응 패널에 표시했습니다.";
  }
  return (
    <section className={styles.section} aria-labelledby="chart-structure-heading" data-date={data?.date}>
      <h3 id="chart-structure-heading">{chartStructureTitle}</h3>
      {loading && <p role="status">선택한 일봉의 저점 구조를 불러오는 중…</p>}
      {error && <p role="alert" className={styles.warning}>{error}</p>}
      {data && (data.enabled ? <>
        {data.data_source === "synthetic_demo" && <p className={styles.synthetic}>합성 데이터 · 검증용</p>}
        {data.signal && data.context
          ? <StructureDay signal={data.signal} context={data.context} sharedNotice={sharedNotice} />
          : <p className={styles.note}>선택일에 추적 중인 저점 구조가 없습니다.</p>}
        {data.warnings.map((warning) => <p key={warning} className={styles.warning}>{warning}</p>)}
      </> : <p className={styles.note}>서버에서 저점 구조 실험이 꺼져 있습니다.</p>)}
    </section>
  );
}
