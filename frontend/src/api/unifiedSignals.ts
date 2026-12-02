import { fetchStructureDay } from "./chartStructure";

export const unifiedSignalsTitle = "통합 롱·숏 요약";

export type UnifiedDirection = "long" | "short" | "neutral";
export type UnifiedStage = "watch" | "structure" | "long_candidate" | "short_candidate" | "long_exit"
  | "invalidated" | "expired" | "none" | "conflict" | "unknown";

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
}

export function getUnifiedSignals(date: string, signal: AbortSignal) {
  return fetchStructureDay<UnifiedSignalsResponse>("unified-signals", unifiedSignalsTitle, date, signal);
}
