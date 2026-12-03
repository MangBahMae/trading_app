import type { DailyBullishEngulfing, EngulfingEvidence, EngulfingShape } from "../api/unifiedSignals";
import styles from "./RapidDropPanel.module.css";

const sourceNames = {
  horizontal: "수동 수평선", zone: "수동 지지 존", trend: "수동 추세선", auto_band: "자동 기준대",
  double_bottom: "더블바텀", triple_bottom: "트리플바텀", rounded_bottom: "둥근 바닥",
};
const reactionNames = {
  support_reaction: "지지 반응", wick_recovery: "꼬리 이탈 후 회복", retest: "지지 재시험", low_retry: "저점 재시험",
};
const closes = {
  above: "상단 위 마감", at_upper: "상단과 같은 가격에 마감", inside: "구간 안에서 마감", at_lower: "하단과 같은 가격에 마감",
};
const number = new Intl.NumberFormat("ko-KR", { maximumSignificantDigits: 17 });

function Candle({ name, bar }: { name: string; bar: NonNullable<EngulfingShape["current"]> }) {
  return <div>
    <strong>{name} · {bar.date}</strong>
    <div>시가 {number.format(bar.open)} · 고가 {number.format(bar.high)} · 저가 {number.format(bar.low)} · 종가 {number.format(bar.close)}</div>
    <div>몸통 {number.format(bar.body_low)} ~ {number.format(bar.body_high)} USDT
      {" · "}{bar.volume === null ? "거래량 미확인" : `거래량 ${number.format(bar.volume)} BTC`}</div>
  </div>;
}

export default function BullishEngulfingEvidence({ evidence }: {
  evidence: EngulfingEvidence & Partial<Pick<DailyBullishEngulfing, "manual_history" | "position_status">>;
}) {
  const { shape, reactions, manual_history: history, position_status: position } = evidence;
  if (!shape.previous || !shape.current || shape.status !== "detected") return null;
  return <div role="group" aria-label={`${shape.occurred_on} 상승 장악형 근거`} data-engulfing-date={shape.occurred_on}>
    <h4>상승 장악형 · {shape.occurred_on} 마감</h4>
    <Candle name="직전 음봉" bar={shape.previous} />
    <Candle name="현재 양봉" bar={shape.current} />
    {history === "unknown" && <div>당시 수동 도형 이력 미확인</div>}
    {history === "partial" && <div>당시 수동 도형 이력 일부만 확인</div>}
    {reactions.length === 0 && <>
      {position === "unavailable" ? <div>지지 반응 판정 보류</div>
        : <div>{history === "recorded" ? "확인된 지지 반응 없음" : "확보된 자료에서 확인된 지지 반응 없음"}</div>}
      <div>모양만으로 후속 진입 조건을 확정하지 않음</div>
    </>}
    {reactions.map((reaction) => <div key={reaction.id} data-engulfing-reaction-id={reaction.id}>
      <strong>{sourceNames[reaction.source]} · {reactionNames[reaction.kind]}</strong>
      <div>지지 {number.format(reaction.bottom)}{reaction.bottom === reaction.top ? "" : ` ~ ${number.format(reaction.top)}`} USDT
        {" · "}{reaction.touched ? "접촉 확인" : "접촉 미확인"}</div>
      {(reaction.bottom !== reaction.top || reaction.reference_price !== reaction.bottom) &&
        <div>판정 기준 가격 {number.format(reaction.reference_price)} USDT</div>}
      <div>종가 {number.format(reaction.close)} USDT · {closes[reaction.close_response]}</div>
      {reaction.drawing_id && <div className={styles.meta}>도형 ID · {reaction.drawing_id}</div>}
      {reaction.version_id && <div className={styles.meta}>도형 버전 · {reaction.version_id}</div>}
      {reaction.anchor_id && <div className={styles.meta}>기준대 ID · {reaction.anchor_id}</div>}
      {reaction.structure_id && <div className={styles.meta}>구조 ID · {reaction.structure_id}</div>}
      {reaction.attempt_id && <div className={styles.meta}>시도 ID · {reaction.attempt_id}</div>}
      {reaction.source_event_ids.length > 0 && <div className={styles.meta}>반응 원본 사건 ID · {reaction.source_event_ids.join(" · ")}</div>}
      {reaction.linked_event_ids.length > 0 && <div className={styles.meta}>연결 통합 사건 ID · {reaction.linked_event_ids.join(" · ")}</div>}
    </div>)}
  </div>;
}
