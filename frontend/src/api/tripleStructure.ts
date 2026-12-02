import { fetchStructureDay, type PricePoint, type StructureDayResponse, type StructureEvent } from "./chartStructure";
import type { DoubleTopContext, DoubleTopSignal } from "./doubleTop";

export const tripleStructureTitle = "트리플바텀·트리플탑 · 실험";

export interface TripleSignal extends StructureEvent {
  pattern: "triple_bottom" | "triple_top";
  kind: "watch" | "confirmed" | "candidate" | "broken" | "false_break" | "invalidated" | "expired";
  tests: [PricePoint & { confirmed_on: string }, PricePoint, PricePoint];
  turns: [PricePoint, PricePoint];
  related_event_ids: string[];
  after_drop: boolean;
  after_surge: boolean;
  breakout_on: string | null;
  retest_on: string | null;
  invalidation: { price: number; comparison: "lt" | "gt" | "gte" };
  long_exit: DoubleTopSignal["long_exit"];
}

export interface TripleContext extends DoubleTopContext {
  slope_recent: number | null;
  slope_previous: number | null;
  slope_bars: number;
}

export interface TripleStructureResponse extends Omit<StructureDayResponse<TripleSignal, TripleContext>, "signal"> {
  signals: TripleSignal[];
}

export function getTripleStructure(date: string, signal: AbortSignal) {
  return fetchStructureDay<TripleStructureResponse>("triple-structure", "트리플 구조", date, signal);
}
