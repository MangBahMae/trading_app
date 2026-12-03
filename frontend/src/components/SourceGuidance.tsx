import type { EventGuidance, GuidanceTransition } from "../api/unifiedSignals";
import styles from "./RapidDropPanel.module.css";
import layout from "./SourceGuidance.module.css";

const fields: Record<string, string> = {
  open: "시가", high: "고가", low: "저가", close: "종가", previous_close: "직전 종가",
  volume: "거래량", volume_ratio: "거래량 배수",
};
const operators: Record<string, string> = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=" };
const numeric = new Intl.NumberFormat("ko-KR", { maximumSignificantDigits: 17 });
const priceFields = new Set(["open", "high", "low", "close", "previous_close"]);
const availabilityLabels = {
  no_followup: "원본에 정의된 후속 단계 없음",
  insufficient: "후속 조건을 확인할 자료 부족",
  ended: "종료된 사건",
};

function Condition({ item, date }: { item: GuidanceTransition["conditions"][number]; date: string }) {
  const { field, op, value, reference } = item;
  const amount = value === null ? null : numeric.format(value) + (field && priceFields.has(field) ? " USDT" : "");
  const comparison = [field && (fields[field] ?? field), op && (operators[op] ?? op), amount ?? reference].filter(Boolean).join(" ");
  return <div className={layout.condition}>
    {item.label}
    {comparison && <div>{comparison}{amount && reference ? ` · ${reference}` : ""}</div>}
    {item.dynamic && <div className={styles.meta}>변동 기준 · {date} 마감 기준, 후속 봉에서 다시 계산</div>}
  </div>;
}

function Transitions({ title, paths, date, stages }: {
  title: string; paths: GuidanceTransition[]; date: string; stages: Record<string, string>;
}) {
  if (!paths.length) return null;
  return <div className={layout.transitions}>
    <strong>{title}</strong>
    {paths.map((path, index) => <div className={layout.path} key={`${path.stage}-${index}`}>
      <div>{stages[path.stage] ?? path.stage}{path.through && ` · 마지막 허용일 ${path.through} 마감`}</div>
      {path.sequence && <div>{path.sequence}</div>}
      {path.conditions.length > 1 && <div className={styles.meta}>아래 조건 모두 충족</div>}
      {path.conditions.map((condition, i) => <Condition key={`${condition.label}-${i}`} item={condition} date={date} />)}
    </div>)}
  </div>;
}

export default function SourceGuidance({ item, sourceName, date, timing, stages, showPrices }: {
  item: EventGuidance; sourceName: string; date: string; timing: string; stages: Record<string, string>; showPrices: boolean;
}) {
  const paths = [...item.next_steps, ...item.exits];
  return <div role="group" aria-label={`${sourceName}의 후속 조건`} data-guidance-source-id={item.source_id}>
    <h4>{sourceName} · 후속 조건</h4>
    <div className={styles.meta}>{stages[item.stage]} · {timing}</div>
    <div>{item.reason}</div>
    <div>{item.summary}</div>
    {showPrices && item.reference_price != null && <div>원본 기준 가격 {numeric.format(item.reference_price)} USDT</div>}
    {showPrices && item.invalidation && <div>{item.status === "ended" ? "종료 당시 조건" :
      item.stage === "watch" ? "관찰 해제 조건" : "무효 조건"} · {item.invalidation}</div>}
    {paths.length > 0 && paths.every((path) => path.through === null) &&
      <div className={styles.meta}>이 원본의 후속 조건에 고정 기한 없음</div>}
    {item.availability !== "defined" && item.summary !== availabilityLabels[item.availability] &&
      <div>{availabilityLabels[item.availability]}</div>}
    {item.availability === "defined" && <Transitions title="다음 단계" paths={item.next_steps} date={date} stages={stages} />}
    {item.availability !== "ended" && <Transitions title="유지·종료 조건" paths={item.exits} date={date} stages={stages} />}
    <div className={styles.meta}>조건 출처 ID · {item.source_id}</div>
  </div>;
}
