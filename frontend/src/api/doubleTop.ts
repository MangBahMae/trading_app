import { fetchStructureDay, type PricePoint, type StructureContext, type StructureDayResponse, type StructureEvent } from "./chartStructure";

export const doubleTopTitle = "고점 재시도·더블탑 · 실험";

export interface DoubleTopSignal extends StructureEvent {
  kind: "high_retry" | "high_retry_failed" | "double_top_confirmed" | "neckline_retest_short"
    | "high_broken" | "false_breakdown" | "invalidated" | "expired";
  first_high: PricePoint & { confirmed_on: string };
  retry_high: PricePoint;
  after_surge: boolean;
  peak_failure: { id: string; date: string; retry_day: string; retry_peak: number; confirmation_below: number } | null;
  breakdown_on: string | null;
  retest_on: string | null;
  long_exit: { id: string; label: string; occurred_on: string; linked_event_id: string | null } | null;
  invalidation: { price: number; comparison: "gt" | "gte" };
}

export interface DoubleTopContext extends StructureContext {
  price_phase: string;
  surge_context: boolean;
  surge_sources: string[];
}

export type DoubleTopResponse = StructureDayResponse<DoubleTopSignal, DoubleTopContext>;

export function getDoubleTop(date: string, signal: AbortSignal) {
  return fetchStructureDay<DoubleTopSignal, DoubleTopContext>("double-top", "고점 구조", date, signal);
}
