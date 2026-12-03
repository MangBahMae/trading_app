import { useEffect, useState } from "react";
import {
  unifiedSignalsTitle, type ContextLevel, type DailyBullishEngulfing, type DecisionGuidance, type EventGuidance, type RoundedStructure,
  type UnifiedContext, type UnifiedDirection, type UnifiedEvent, type UnifiedSignalsResponse,
} from "../api/unifiedSignals";
import SourceGuidance from "./SourceGuidance";
import BullishEngulfingEvidence from "./BullishEngulfingEvidence";
import styles from "./RapidDropPanel.module.css";
import layout from "./RiseResponsePanel.module.css";
import { dateToDayNumber } from "./chart/timeAxis";

const price = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 6 });
const slopePercent = new Intl.NumberFormat("ko-KR", { style: "percent", maximumFractionDigits: 3, signDisplay: "exceptZero" });
const groups = [["long", "롱 방향 근거"], ["short", "숏 방향 근거"], ["neutral", "기타 근거"]] as const;
const statuses = { new: "신규", maintained: "유지", ended: "종료" };
const sourceNames: Record<string, string> = {
  rapid_drop: "급락 대응", rise: "상승 대응", breakout: "돌파·재시험", double_bottom: "더블바텀",
  double_top: "더블탑", triple_bottom: "트리플바텀", triple_top: "트리플탑", rounded_bottom: "둥근 바닥", rounded_top: "둥근 천장",
  daily_bullish_engulfing: "일봉 상승 장악형",
};
const engulfingLabels = {
  shape_only: "상승 장악형 · 모양 참고",
  support_watch: "롱 관찰 · 지지 반응 동반 상승 장악형",
  candidate_evidence: "상승 장악형 · 기존 롱 후보의 추가 근거",
};
const stages = {
  watch: "관찰", structure: "구조 확인", long_candidate: "롱 후보", short_candidate: "숏 후보",
  long_exit: "기존 롱 종료 주의", invalidated: "무효", expired: "만료", none: "판단 없음", conflict: "충돌", unknown: "미확인",
};
const transitionStages = {
  ...stages, retest_touch: "재시험 접촉", maintained: "유지", released: "관찰 해제",
};
const emaDirections = { up: "상승", down: "하락", flat: "보합", unknown: "방향 미확인" };
const emaPositions = { above: "종가가 선 위", below: "종가가 선 아래", at: "종가가 선과 일치", unknown: "종가 위치 미확인" };
const dayMs = 86_400_000;
const lastClosedDay = () => new Date(Date.now() - dayMs).toISOString().slice(0, 10);

function useExpectedDay(live: boolean) {
  const [day, setDay] = useState(lastClosedDay);
  useEffect(() => {
    if (!live) return;
    let timer: number;
    const update = () => {
      setDay(lastClosedDay());
      window.clearTimeout(timer);
      timer = window.setTimeout(update, dayMs - Date.now() % dayMs);
    };
    update();
    document.addEventListener("visibilitychange", update);
    window.addEventListener("focus", update);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("focus", update);
    };
  }, [live]);
  return day;
}

function NearbyLevel({ name, level }: { name: string; level: ContextLevel | null }) {
  if (!level) return <div>당시 확인된 {name} 없음</div>;
  return <div>{name} {price.format(level.price)} · {level.source}
    <div>종가에서 {price.format(level.distance)} USDT ({price.format(level.distance_pct)}%)</div>
    {level.source_id && <div className={styles.meta}>근거 ID · {level.source_id}</div>}
  </div>;
}

function MarketContext({ context }: { context: UnifiedContext }) {
  const slope = (value: number | null) => value === null ? "미확인" : `${slopePercent.format(value)}/봉`;
  const explanations = context.explanations;
  return <>
    <h4>지지·저항선, 존, 추세선</h4>
    {context.levels.map((level) => <div key={level}>{level}</div>)}
    {explanations && <>
      <NearbyLevel name="상위 저항" level={explanations.resistance} />
      <NearbyLevel name="하위 지지" level={explanations.support} />
    </>}
    <h4>기울기</h4>
    {explanations && <div>{explanations.slope.label}</div>}
    <div>종가 로그 기울기 · 최근 {context.slope_bars}봉 {slope(context.slope_recent)} · 직전 {context.slope_bars}봉 {slope(context.slope_previous)}</div>
    {(["high", "low"] as const).map((kind) => {
      const name = kind === "high" ? "고점 기울기" : "저점 기울기";
      const swing = context.swing_slopes?.find((item) => item.kind === kind);
      if (!swing) return <div key={kind}>{name} · {context.swing_slopes ? "확정점 부족" : "미확인"}</div>;
      const direction = swing.price_per_bar > 0 ? "상승" : swing.price_per_bar < 0 ? "하락" : "수평";
      return <div key={kind}>{name} · {direction} {price.format(swing.price_per_bar)} USDT/봉 ({swing.bars}봉)
        <div className={styles.meta}>{swing.start.date} {price.format(swing.start.price)} → {swing.end.date} {price.format(swing.end.price)}
          {" · 확정 "}{swing.start.confirmed_on} / {swing.end.confirmed_on}</div>
      </div>;
    })}
    <h4>EMA, 캔들패턴, 거래량</h4>
    {context.ema.map((ema) => <div key={ema.period}>EMA{ema.period} {ema.value === null ? "미확인"
      : `${price.format(ema.value)} · ${emaDirections[ema.direction]} · ${emaPositions[ema.position]}`}</div>)}
    <div>{explanations?.volume.label ?? `거래량 · 직전 ${context.volume_bars}봉 평균 대비 ${context.volume_ratio === null ? "미확인" : `${price.format(context.volume_ratio)}배`}`}</div>
    <div>캔들 모양 · {context.candle_shape ?? "해당 없음"}</div>
  </>;
}

function RoundedEvidence({ rounded }: { rounded: RoundedStructure }) {
  const bottom = rounded.pattern === "rounded_bottom";
  const phaseNames: Record<string, string> = {
    trend: bottom ? "하락 진행" : "상승 진행", slowing: bottom ? "하락 둔화" : "상승 둔화",
    flat: "횡보", turn: bottom ? "상승 전환" : "하락 전환",
  };
  return <div role="group" aria-label={`${sourceNames[rounded.pattern]} 형성 과정`}>
    <div>형성 시작 {rounded.started_on}</div>
    <div>최초 탐지 {rounded.detected_on} · 종가 {price.format(rounded.detected_close)}</div>
    <div>{bottom ? "상단" : "하단"} 경계 {price.format(rounded.boundary_price)} · {rounded.boundary_on}</div>
    <div>{rounded.confirmed_on ? `경계 종가 ${bottom ? "돌파" : "이탈"} 확인 ${rounded.confirmed_on}` : "경계 종가 확인 기록 없음"}</div>
    <div>이 단계의 발행 종가 {price.format(rounded.issued_close)}</div>
    {rounded.phases.map((phase) => <div key={phase.stage} className={styles.meta}>
      {phaseNames[phase.stage] ?? phase.stage} · {phase.start_on} ~ {phase.end_on} · {price.format(phase.start_price)} → {price.format(phase.end_price)}
      {` (${price.format(phase.change_pct)}%)`}
    </div>)}
    <div className={styles.meta}>구조 ID · {rounded.structure_id}</div>
  </div>;
}

function eventTiming(event: Pick<UnifiedEvent, "occurred_on" | "status">, selectedDay: string) {
  const selected = dateToDayNumber(selectedDay), issued = dateToDayNumber(event.occurred_on);
  const age = selected !== null && issued !== null && selected >= issued ? ` · ${selected - issued}봉 경과` : "";
  return `${statuses[event.status]} · ${event.occurred_on} ${event.status === "ended" ? "종료" : "발행"}${age}`;
}

function EventEvidence({ event, date, singleBar, guidance }: {
  event: UnifiedEvent; date: string; singleBar: boolean; guidance?: EventGuidance[];
}) {
  const retestOn = event.retest_on ?? event.rounded?.retest_on;
  const retest = retestOn ? `재시험일 ${retestOn}` : null;
  const separatePrices = Boolean(guidance && guidance.length > 1 &&
    guidance.every((item) => item.reference_price !== undefined && item.invalidation !== undefined));
  return <li className={styles.signal} data-event-id={event.id} data-rounded-pattern={event.rounded?.pattern}>
    <div>{event.label}</div>
    <div>{stages[event.stage]} · {eventTiming(event, date)}</div>
    {event.sources.length > 0 && <div>출처 · {event.sources.map((source) => sourceNames[source] ?? source).join(" · ")}</div>}
    {!separatePrices && event.reference_price !== null && <div>기준 가격 {price.format(event.reference_price)}</div>}
    {event.rounded && <RoundedEvidence rounded={event.rounded} />}
    {event.rounded?.retest_on && event.retest_on && event.rounded.retest_on !== event.retest_on &&
      <div>둥근 구조 재시험일 {event.rounded.retest_on}</div>}
    {!separatePrices && event.invalidation && <div>{guidance?.length && event.status === "ended" ? "종료 당시 조건" :
      event.stage === "watch" ? "관찰 해제 조건" : "무효 조건"} · {event.invalidation}</div>}
    {retest && <div>{retest}</div>}
    {singleBar && <div>당일 마감에만 표시하는 관찰</div>}
    {!singleBar && !guidance?.length && (event.valid_through ? <div>유효 기한 {event.valid_through} 마감까지</div>
      : event.status !== "ended" && event.stage !== "none" && <div>{event.status === "maintained" && "선택일에도 유지 · "}원본에 고정 기한 없음</div>)}
    {event.evidence.filter((line) => line !== retest).map((line) => <div key={line}>{line}</div>)}
    {event.bullish_engulfing?.map((item) => {
      const day = item.shape.occurred_on;
      if (!day || day > date) return null;
      return day === date
        ? <div key={day}>이 사건에 연결된 상승 장악형 · {day} 마감</div>
        : <BullishEngulfingEvidence key={day} evidence={item} />;
    })}
    {guidance?.map((item) => <SourceGuidance key={`${item.source}:${item.source_id}`} item={item} date={date} timing={eventTiming(item, date)}
      stages={transitionStages} sourceName={sourceNames[item.source] ?? item.source} showPrices={separatePrices} />)}
    <div className={styles.meta}>대표 사건 ID · {event.id}</div>
    {event.source_ids.length > 0 && <div className={styles.meta}>원본 사건 ID · {event.source_ids.join(" · ")}</div>}
    {event.related_ids.length > 0 && <div className={styles.meta}>연결 사건 ID · {event.related_ids.join(" · ")}</div>}
  </li>;
}

function Evidence({ data, byEvent, engulfing }: {
  data: UnifiedSignalsResponse; byEvent?: Map<string, EventGuidance[]>; engulfing?: DailyBullishEngulfing;
}) {
  const patterns = [...new Set(data.signals.flatMap((event) => event.sources)
    .filter((source) => source.startsWith("double_") || source.startsWith("triple_") || source.startsWith("rounded_")))];
  const explanations = data.context?.explanations;
  const notes = explanations?.evidence.filter((line) => !data.market?.evidence.includes(line)) ?? [];
  const cautions = explanations?.cautions.filter((line) => !data.cautions.includes(line)) ?? [];
  return <details className={styles.details}>
    <summary>판정 근거와 원본 사건</summary>
    <h4>시장 근거</h4>
    {data.market?.evidence.map((line) => <div key={line}>{line}</div>)}
    {data.context ? <MarketContext context={data.context} /> : <div>선택일 시장 지표 미확인</div>}
    {engulfing && <BullishEngulfingEvidence evidence={engulfing} />}
    <h4>차트 구조</h4>
    <div>{patterns.length ? patterns.map((source) => sourceNames[source]).join(" · ")
      : data.decision.stage === "unknown" ? "구조 근거 미확인" : "선택일 차트 구조 신호 없음"}</div>
    {notes.map((line) => <div key={line}>{line}</div>)}
    {cautions.map((line) => <div key={line} className={styles.caution}>주의 · {line}</div>)}
    {groups.map(([direction, title]) => {
      const events = data.signals.filter((event) => event.direction === direction);
      if (!events.length) return null;
      return <div key={direction}>
        <h4>{title}</h4>
        <ul aria-label={title} className={styles.list}>{events.map((event) => <EventEvidence key={event.id} event={event}
          date={data.date} singleBar={explanations?.single_bar_ids?.includes(event.id) ?? false} guidance={byEvent?.get(event.id)} />)}</ul>
      </div>;
    })}
    {data.decision.event_ids.length > 0 && <div className={styles.meta}>대표 판단 근거 ID · {data.decision.event_ids.join(" · ")}</div>}
  </details>;
}

function Summary({ data, guidance }: { data: UnifiedSignalsResponse; guidance?: DecisionGuidance }) {
  const { decision } = data;
  const pattern = data.daily_bullish_engulfing;
  const engulfing = pattern?.shape.status === "detected" && pattern.shape.occurred_on === data.date ? pattern : undefined;
  const byId = new Map(data.signals.map((event) => [event.id, event]));
  const contributors = decision.event_ids.map((id) => byId.get(id)).filter((event): event is UnifiedEvent => Boolean(event));
  let candidate: UnifiedDirection | undefined;
  const isCandidate = decision.stage === "long_candidate" || decision.stage === "short_candidate";
  if (isCandidate) {
    const direction = decision.stage === "long_candidate" ? "long" : "short";
    // 시장이나 EMA 문구만으로 후보를 강조하지 않는다. 선택일의 실제 후보와 출처 ID가 함께 있어야 한다.
    if (decision.direction === direction && contributors.some((event) =>
      event.stage === decision.stage && event.direction === direction && event.status !== "ended"
      && event.source_ids.length > 0)) candidate = direction;
  }
  const missingSource = isCandidate && !candidate;
  const warn = decision.stage === "conflict" || decision.stage === "long_exit";
  const primary = contributors[0];
  const byEvent = new Map<string, EventGuidance[]>();
  if (!missingSource && guidance) {
    for (const item of guidance.events) {
      const event = byId.get(item.event_id);
      if (!event?.source_ids.includes(item.source_id) || !event.sources.includes(item.source)
        || event.stage !== item.stage || event.direction !== item.direction || item.occurred_on > data.date) continue;
      const group = byEvent.get(event.id);
      if (group) group.push(item);
      else byEvent.set(event.id, [item]);
    }
  }
  function representativeGuide(event: UnifiedEvent | undefined) {
    if (!event) return undefined;
    const items = byEvent.get(event.id);
    return items?.find((item) => item.source_id === event.id) ?? items?.[0];
  }
  const mainGuide = representativeGuide(primary);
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
      {engulfing?.classification && <div><dt>일봉 캔들</dt>
        <dd data-engulfing-mode={engulfing.classification}>{engulfingLabels[engulfing.classification]}
          {engulfing.position_status === "unavailable" && <div>지지 반응 판정 보류</div>}
        </dd>
      </div>}
      {primary && !missingSource && decision.stage !== "conflict" && decision.stage !== "unknown" &&
        <div><dt>사건 상태</dt><dd>{eventTiming(primary, data.date)}</dd></div>}
      {decision.stage === "none" && <div><dt>판단 이유</dt><dd>마감봉에서 유효한 방향 신호 없음</dd></div>}
      {decision.stage === "unknown" && <div><dt>보류 이유</dt><dd>{data.warnings.join(" · ") || "원본 판정 근거 미확인"}</dd></div>}
      {mainGuide && decision.stage !== "conflict" && <>
        <div><dt>현재 판단 근거</dt><dd>{mainGuide.reason}</dd></div>
        <div><dt>{decision.stage === "long_exit" ? "롱 보유 시 다음 확인" : "다음 확인"}</dt><dd>{mainGuide.summary}</dd></div>
      </>}
      {decision.stage === "conflict" && guidance?.conflict && <div>
        <dt>충돌 유형</dt><dd data-conflict-kind={guidance.conflict.kind}>{guidance.conflict.label}</dd>
      </div>}
      {decision.stage === "conflict" && groups.slice(0, 2).map(([side, title]) => {
        const sameSide = contributors.filter((event) => event.direction === side);
        const first = sameSide[0];
        const others = sameSide.slice(1);
        const fresh = others.filter((event) => event.status === "new").length;
        const sideGuide = representativeGuide(first);
        return first && <div key={side}><dt>{title}</dt><dd>{first.label}
          <div className={styles.meta}>{stages[first.stage]} · {eventTiming(first, data.date)}</div>
          {sideGuide && <div>다음 확인 · {sideGuide.summary}</div>}
          {others.length > 0 && <div className={styles.meta}>그 외 {[
            fresh > 0 && `신규 ${fresh}건`, others.length > fresh && `유지 ${others.length - fresh}건`,
          ].filter(Boolean).join(" · ")}</div>}</dd></div>;
      })}
    </dl>
    <Evidence data={data} byEvent={byEvent} engulfing={engulfing} />
  </>;
}

export default function UnifiedSignalsPanel({ data, date, lastDate, observation, loading, error, suspended }: {
  data: UnifiedSignalsResponse | null; date: string; lastDate: string; observation: boolean;
  loading: boolean; error: string | null; suspended: boolean;
}) {
  const live = observation && data?.enabled === true && data.data_source === "market";
  const expected = useExpectedDay(live);
  const delayed = live && lastDate < expected;
  const current = !loading && !suspended && !error && data?.date === date;
  return <section className={styles.section} aria-labelledby="unified-signals-heading" data-date={data?.date}>
    <h3 id="unified-signals-heading">{unifiedSignalsTitle}</h3>
    <p className={styles.meta}>UTC 마감 일봉 · <time dateTime={date}>{date}</time></p>
    {loading && <p role="status">선택한 일봉의 통합 요약을 불러오는 중…</p>}
    {suspended && !loading && <p className={styles.warning}>시세 갱신 실패 · 통합 판단 보류</p>}
    {error && <p role="alert" className={styles.warning}>{error}</p>}
    {data && (data.enabled ? <>
      {data.data_source === "synthetic_demo" && <p className={styles.synthetic}>합성 데이터 · 검증용</p>}
      {delayed && <p role="status" className={styles.warning}>마감 시세 지연 · 차트 마지막 일봉 {lastDate} / 기대 마감일 {expected} UTC.
        {date === lastDate ? " 현재 판단을 보류합니다." : " 선택한 과거 일봉의 판단을 표시합니다."} 시세를 새로고침하세요.</p>}
      {(!delayed || date !== lastDate) && (!data.daily_bullish_engulfing || current) && <Summary data={data}
        guidance={current && data.guidance?.date === date &&
          data.decision.stage !== "unknown" ? data.guidance : undefined} />}
      {data.decision.stage !== "unknown" && data.warnings.map((message) => <p key={message} className={styles.warning}>{message}</p>)}
    </> : <p className={styles.note}>서버에서 통합 롱·숏 요약이 꺼져 있습니다.</p>)}
  </section>;
}
