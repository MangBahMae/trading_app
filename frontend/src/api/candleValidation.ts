export type Direction = "long" | "short";
export type Move = "up" | "flat" | "down";
export type Trend = Move | "unknown";

interface TrendCounts {
  n: number;
  up: number;
  flat: number;
  down: number;
}

export interface HorizonRow {
  direction: Direction;
  horizon: number;
  total: number;
  complete: number;
  pending: number;
  missing_data: number;
  up: number;
  flat: number;
  down: number;
  whole_path_flat: number;
  hit_pct: number | null;
  median_adverse_pct: number | null;
  median_favorable_pct: number | null;
  responded: number;
  median_reaction_bars: number | null;
  control_n: number;
  control_hit_pct: number | null;
  matched_n: number;
  matched_signal_n: number;
  matched_hit_pct: number | null;
  matched_signal_hit_pct: number | null;
  nonoverlap_n: number;
  nonoverlap_hit_pct: number | null;
  block_ci95_pct: [number, number] | null;
  prior_up: TrendCounts & {
    slowing: number;
    control: TrendCounts;
    median_max_up_pct: number | null;
    responded: number;
    median_reaction_bars: number | null;
  };
  by_trend: Record<Trend, TrendCounts & { control: TrendCounts }>;
}

export interface PriceBar {
  day: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface SignalCase {
  day: string;
  direction: Direction;
  label: string;
  prior_trend: Trend;
  close: number;
  path: PriceBar[];
  outcomes: {
    horizon: number;
    status: "complete" | "pending" | "missing_data";
    move: Move | null;
    return_pct: number | null;
    adverse_pct: number | null;
    favorable_pct: number | null;
    reaction_bars: number | null;
  }[];
}

export interface Observations {
  dataset: { symbol: string; first_day: string; last_day: string; bars: number; source: string };
  policy: { neutral_band_pct: number; context_bars: number; volatility_cut_pct: number; block_days: number; horizons: number[] };
  counts: { long: number; short: number; simultaneous_days: number; invalidated: number; reference: number; no_signal_days: number };
  rows: HorizonRow[];
  cases: SignalCase[];
}

interface TradeStats {
  closed: number;
  wins: number;
  net_win_rate_pct: number | null;
  mean_net_return_pct: number | null;
}

export interface TradeSegment extends TradeStats {
  id: "all" | "early" | "late";
  start_day: string;
  end_day: string;
  signals: number;
  losses: number;
  breakeven: number;
  mean_gross_return_pct: number | null;
  skipped_overlap: number;
  skipped_conflict: number;
  excluded_boundary: number;
  pending: number;
  missing_data: number;
  by_direction: Record<Direction, TradeStats>;
}

export interface TradeReport {
  split_day: string;
  policy: {
    stop_pct: number;
    target_pct: number;
    max_bars: number;
    fee_pct_per_side: number;
    slippage_pct_per_side: number;
    early_sample_pct: number;
  };
  segments: TradeSegment[];
}

export interface ValidationReport {
  observations: Observations;
  trades: TradeReport;
}

export async function getCandleValidation(signal: AbortSignal): Promise<ValidationReport> {
  const base = import.meta.env.VITE_API_BASE_URL ?? "";
  const response = await fetch(`${base}/api/candle-validation`, { signal });
  if (!response.ok) throw new Error(`집계 요청이 실패했습니다 (HTTP ${response.status}).`);
  return response.json();
}
