import { fetchStructureDay } from "./chartStructure";
import type { StructureOverlay } from "../components/chart/structureOverlay";

export const unifiedSignalsTitle = "통합 롱·숏 요약";

export type UnifiedDirection = "long" | "short" | "neutral";
export type UnifiedStage = "watch" | "structure" | "long_candidate" | "short_candidate" | "long_exit"
  | "invalidated" | "expired" | "none" | "conflict" | "unknown";

interface EngulfingBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  body_low: number;
  body_high: number;
  volume: number | null;
}

export interface EngulfingShape {
  status: "detected" | "not_detected" | "unavailable";
  occurred_on: string | null;
  previous: EngulfingBar | null;
  current: EngulfingBar | null;
  reason: string | null;
}

export interface EngulfingReaction {
  id: string;
  occurred_on: string;
  source: "horizontal" | "zone" | "trend" | "auto_band" | "double_bottom" | "triple_bottom" | "rounded_bottom";
  kind: "support_reaction" | "wick_recovery" | "retest" | "low_retry";
  bottom: number;
  top: number;
  reference_price: number;
  close: number;
  touched: boolean;
  close_response: "above" | "at_upper" | "inside" | "at_lower";
  version_id: string | null;
  drawing_id: string | null;
  anchor_id: string | null;
  structure_id: string | null;
  attempt_id: string | null;
  source_event_ids: string[];
  linked_event_ids: string[];
}

export interface EngulfingEvidence {
  shape: EngulfingShape;
  reactions: EngulfingReaction[];
}

export interface DailyBullishEngulfing extends EngulfingEvidence {
  classification: "shape_only" | "support_watch" | "candidate_evidence" | null;
  manual_history: "recorded" | "unknown" | "partial";
  position_status?: "evaluated" | "unavailable";
}

export interface RoundedStructure {
  pattern: "rounded_bottom" | "rounded_top";
  structure_id: string;
  started_on: string;
  detected_on: string;
  detected_close: number;
  boundary_price: number;
  boundary_on: string;
  confirmed_on: string | null;
  retest_on: string | null;
  issued_close: number;
  phases: { stage: string; start_on: string; end_on: string; start_price: number; end_price: number; change_pct: number }[];
}

export interface UnifiedEvent {
  id: string;
  source_ids: string[];
  related_ids: string[];
  sources: string[];
  stage: UnifiedStage;
  direction: UnifiedDirection;
  label: string;
  status: "new" | "maintained" | "ended";
  occurred_on: string;
  retest_on?: string | null;
  reference_price: number | null;
  invalidation: string | null;
  valid_through: string | null;
  evidence: string[];
  rounded?: RoundedStructure;
  bullish_engulfing?: EngulfingEvidence[];
}

export interface ContextLevel {
  price: number;
  distance: number;
  distance_pct: number;
  source: string;
  source_id: string | null;
}

export interface GuidanceTransition {
  stage: string;
  conditions: {
    label: string;
    field: string | null;
    op: string | null;
    value: number | null;
    reference: string | null;
    dynamic: boolean;
  }[];
  sequence: string | null;
  through: string | null;
}

export interface EventGuidance {
  event_id: string;
  source_id: string;
  source: string;
  stage: UnifiedStage;
  direction: UnifiedDirection;
  status: UnifiedEvent["status"];
  occurred_on: string;
  reference_price?: number | null;
  invalidation?: string | null;
  reason: string;
  summary: string;
  availability: "defined" | "no_followup" | "insufficient" | "ended";
  next_steps: GuidanceTransition[];
  exits: GuidanceTransition[];
}

export interface DecisionGuidance {
  date: string;
  conflict: { kind: "candidate_candidate" | "candidate_evidence" | "evidence_evidence"; label: string } | null;
  events: EventGuidance[];
}

export interface UnifiedContext {
  ema: {
    period: 20 | 50 | 200;
    value: number | null;
    direction: "up" | "down" | "flat" | "unknown";
    position: "above" | "below" | "at" | "unknown";
  }[];
  slope_recent: number | null;
  slope_previous: number | null;
  slope_bars: number;
  swing_slopes?: {
    kind: "high" | "low";
    start: { date: string; confirmed_on: string; price: number };
    end: { date: string; confirmed_on: string; price: number };
    bars: number;
    price_per_bar: number;
  }[];
  volume_ratio: number | null;
  volume_bars: number;
  candle_shape: string | null;
  levels: string[];
  explanations?: {
    single_bar_ids?: string[];
    volume: { state: string; current: number | null; prior_mean: number | null; ratio: number | null; lookback: number; label: string };
    slope: { direction: "up" | "down" | "flat" | "unknown"; change: string; label: string };
    resistance: ContextLevel | null;
    support: ContextLevel | null;
    evidence: string[];
    cautions: string[];
  };
}

export interface UnifiedSignalsResponse {
  enabled: boolean;
  symbol: "BTCUSDT";
  interval: "1d";
  date: string;
  data_source: string;
  market: { label: string; evidence: string[] } | null;
  decision: { stage: UnifiedStage; direction: UnifiedDirection; label: string; event_ids: string[] };
  cautions: string[];
  context: UnifiedContext | null;
  signals: UnifiedEvent[];
  warnings: string[];
  guidance?: DecisionGuidance;
  daily_bullish_engulfing?: DailyBullishEngulfing;
  structure_overlays?: StructureOverlay[];
}

export function getUnifiedSignals(date: string, signal: AbortSignal) {
  return fetchStructureDay<UnifiedSignalsResponse>("unified-signals", unifiedSignalsTitle, date, signal);
}
