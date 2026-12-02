import type { RapidDropPhase } from "../types/rapidDrop";

const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "";
export const chartStructureTitle = "저점 재시도·더블바텀 · 실험";

export interface PricePoint {
  date: string;
  price: number;
}

export interface StructureEvent {
  id: string;
  structure_id: string;
  label: string;
  occurred_on: string;
  close: number;
  reference_price: number;
  valid_through: string | null;
  neckline: PricePoint;
  previous_id: string | null;
  linked_event_id: string | null;
  publication: "independent" | "linked" | "pending";
  status: "new" | "maintained" | "ended";
}

export interface StructureSignal extends StructureEvent {
  kind: "low_retry" | "double_bottom_confirmed" | "neckline_retest" | "low_broken"
    | "false_breakout" | "invalidated" | "expired";
  invalid_below: number;
  first_low: PricePoint & { confirmed_on: string };
  retry_low: PricePoint;
  after_drop: boolean;
  breakout_on: string | null;
}

export interface StructureContext {
  market: string;
  ema_regime: "bullish" | "bearish" | "convergence" | "mixed" | null;
  price_direction: "up" | "down" | "mixed" | "unknown";
  drop_phase: RapidDropPhase;
  accelerating: boolean | null;
  candle_shape: string | null;
  volume_ratio: number | null;
  volume_bars: number;
}

export interface StructureDayResponse<S, C = StructureContext> {
  date: string;
  enabled: boolean;
  symbol: "BTCUSDT";
  interval: "1d";
  data_source: string;
  signal: S | null;
  events: S[];
  context: C | null;
  warnings: string[];
}

export type ChartStructureResponse = StructureDayResponse<StructureSignal>;

export async function fetchStructureDay<T extends Pick<ChartStructureResponse, "date" | "symbol" | "interval">>(
  path: string, name: string, date: string, signal: AbortSignal,
) {
  const response = await fetch(`${API_BASE_URL}/api/${path}?date=${encodeURIComponent(date)}`, { signal });
  if (!response.ok) throw new Error(`${name} 조회 실패 (${response.status})`);
  const data: T = await response.json();
  if (data.date !== date || data.symbol !== "BTCUSDT" || data.interval !== "1d") {
    throw new Error(`선택한 BTCUSDT 일봉과 ${name} 응답이 일치하지 않습니다.`);
  }
  return data;
}

export function getChartStructure(date: string, signal: AbortSignal) {
  return fetchStructureDay<ChartStructureResponse>("chart-structure", "저점 구조", date, signal);
}
