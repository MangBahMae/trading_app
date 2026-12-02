const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "";

export const priceDirections = {
  up: "고점·저점 상승", down: "고점·저점 하락", mixed: "고점·저점 엇갈림", unknown: "방향 미확인",
};

export interface RiseEvent {
  kind: string;
  label: string;
  id: string;
  date: string;
  evidence?: string[];
  first_peak_day?: string;
  pullback_day?: string;
  retry_day?: string;
  peak_relation?: string;
  confirmation_below?: number;
  confirmation_close?: number;
  watch_breakout?: number;
  related_id?: string;
  related?: string;
  version?: string;
}

interface ConfirmedSwing {
  date: string;
  confirmed_on: string;
  price: number;
}

export interface RiseResponse {
  enabled: boolean;
  date: string;
  symbol: "BTCUSDT";
  interval: "1d";
  data_source: string;
  market: string;
  long_exit: string;
  short_signal: string;
  events: RiseEvent[];
  details: {
    market?: {
      ema_regime?: "bullish" | "bearish" | "convergence" | "mixed" | null;
      ema50?: number | null;
      ema200?: number | null;
      price_direction?: "up" | "down" | "mixed" | "unknown";
      price_phase?: string;
      swing_highs?: ConfirmedSwing[];
      swing_lows?: ConfirmedSwing[];
      candle_shape?: string | null;
      surge_sources?: string[];
      surge_context?: boolean;
      bullish_body_pct?: number | null;
      window_returns_pct?: Record<string, number>;
      impulse_floor?: number | null;
      first_peak?: number | null;
      pullback_close?: number | null;
      retry_peak?: number | null;
      overlap_ratio?: number | null;
      high_advance_pct?: number | null;
      watch_breakout?: number | null;
      active_watches?: { id: string; date: string; watch_breakout: number }[];
    };
    drawings?: {
      trendline_status?: string;
      support_status?: string;
      active_short_ids?: string[];
      levels?: {
        kind: string;
        version: string;
        source?: string;
        price?: number;
        current_price?: number | null;
        bottom?: number;
        top?: number;
        state: string;
        rule?: string;
        time1?: string;
        price1?: number;
        time2?: string;
        price2?: number;
        touch_date?: string | null;
        touch_low?: number | null;
        pivot_date?: string | null;
        confirmed_on?: string | null;
      }[];
    };
    lifecycle?: {
      id: string;
      label: string;
      source: string;
      status: "new" | "maintained" | "released" | "invalidated";
      started_on: string;
      ended_on?: string | null;
      age_days: number;
      reason?: string;
    }[];
    warnings?: string[];
  };
}

export async function getRiseResponse(date: string, signal: AbortSignal): Promise<RiseResponse> {
  const response = await fetch(`${API_BASE_URL}/api/rise-response?date=${encodeURIComponent(date)}`, { signal });
  if (!response.ok) throw new Error(`상승 대응 조회 실패 (${response.status})`);
  const result: RiseResponse = await response.json();
  if (result.date !== date || result.interval !== "1d" || result.symbol !== "BTCUSDT") {
    throw new Error("선택한 BTCUSDT 일봉과 상승 대응 응답이 일치하지 않습니다.");
  }
  return result;
}
