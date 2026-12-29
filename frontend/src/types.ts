// 백엔드 backend/app/schemas/position_sizing.py 대응 타입

export type Direction = "long" | "short";

export interface PriceWeightItem {
  price: number;
  weight: number;
}

export interface CalculateRequest {
  balance: number;
  risk_pct: number;
  direction: Direction;
  entries: PriceWeightItem[];
  stop_loss: number;
  take_profits: PriceWeightItem[];
  margin?: number | null;
}

export interface TpResult {
  price: number;
  weight_pct: number;
  r_multiple: number;
}

export interface CalculateResponse {
  avg_entry: number;
  stop_pct: number;
  risk_amount: number;
  position_size: number | null;
  btc_quantity: number | null;
  leverage: number | null;
  tp_results: TpResult[];
  weighted_avg_r: number | null;
  warnings: string[];
  warning_messages: string[];
}

export interface ExchangeRateResponse {
  rate: number;
  source: "live" | "fallback";
}

// 진입가/TP가 동적 리스트 UI에서 쓰는 행 단위 - 삭제 시 인덱스가 밀려도
// key가 안 꼬이게 안정적인 id를 붙인다(기존 Streamlit _render_price_weight_list와
// 동일한 이유).
export interface PriceWeightRow {
  id: number;
  price: number;
  weight: number;
}

// --- 신호 스캐너(대시보드) - backend/app/schemas/dashboard.py 대응 ---

export type SignalDirection = "long" | "short" | "reference";

export interface Candle {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema9: number | null;
  ema20: number | null;
  ema50: number | null;
  ema200: number | null;
  rsi: number | null;
}

export interface DateRange {
  min: string;
  max: string;
}

// 일봉 전용: 추세와 위험 단계 (주봉 응답에는 없다)
export type TrendName = "정배열" | "역배열" | "없음";

export interface RiskInfo {
  level: number;               // 충족한 위험 조건 개수 0~3
  stage: "없음" | "주의" | "위험" | "금지";
  conditions: string[];
}

export interface SignalItem {
  text: string;
  direction: SignalDirection;
  // 신호 구조 확장 필드 - 아직 백엔드가 채우지 않아 null/[]로 내려옴(화면 미사용)
  source?: "zone" | "line" | "ema" | null;
  tier?: "strong" | "mid" | "weak" | null;
  evidence?: string[];
  // 신호를 만든 도형(존)의 id/생성일 - 존 신호만 채워지고 나머지는 null
  ref_id?: number | null;
  ref_created_at?: string | null;
  // 캔들 패턴 신호만: 캔들 고가~저가가 (오른쪽으로 연장된) 존과 겹치면 true, 아니면 false. 그 밖의 신호는 null.
  near_zone?: boolean | null;
  // 캔들 패턴 신호만: 고점/저점 캔들의 다음 봉(t+1)에서 난 신호면 true(텍스트에도 "(다음 봉)"이 붙는다), 당일 신호면 false
  next_bar?: boolean | null;
  // 일봉만: 위험 단계와 원래 방향(side). 위험/금지로 빠져 reference가 된 신호에도 남는다. 원래부터 참고인 신호는 null.
  risk?: (RiskInfo & { side: Direction }) | null;
  // 일봉만: 개수에 센 투매 소진/급락 저점·직전 고점 재방문의 무효선 문구 ("62,006 아래로 마감하면 무효", 숏은 "87,396 위로 마감하면 무효")
  invalidation?: string | null;
}

// 봉 간격: 1D 일봉 / 1W 주봉 (상단 바 전환)
export type Timeframe = "1D" | "1W";

export type DivergenceType = "regular_bullish" | "regular_bearish" | "hidden_bullish" | "hidden_bearish";

export interface DivergenceMarker {
  type: DivergenceType;
  label: string;
  prev_date: string;
  prev_price: number;
  prev_rsi: number;
  structure_date: string;
  price: number;
  rsi: number;
  confirmed_date: string;
}

export type LineType = "horizontal" | "trend" | "zone";

export interface ManualLine {
  id: number;
  symbol: string;
  interval: string;
  line_type: LineType;
  time1: string | null;
  price1: number;
  time2: string | null;
  price2: number | null;
  created_at: string;
  label: string;
}

// 차트에 그릴 더블바텀(long)의 W / 더블탑(short)의 M
export interface DoublePatternLine {
  side: Direction;
  status: "completed" | "forming";   // 만드는 중은 마지막 날 것만 온다
  small: boolean;                    // 더 큰 패턴에 딸린 작은 것 - 얇고 흐리게
  height: number;
  neckline: number;                  // 완성선
  points: { date: string; price: number }[];   // 시작점, 첫 저점, 가운데 고점, 두 번째 저점, 끝
}

// 골든/데드크로스 발생과 예고 (일봉만, 표시 전용 - 신호 개수와 위험 단계에 안 들어간다)
export interface EmaCross {
  kind: "golden" | "dead";
  status: "crossed" | "notice";
  price: number | null;   // 예고만: 크로스가 나는 다음 날 종가(차트 점선의 높이)
  text: string;
}

// 재방문 신호가 가리키는 캔들과 가격 구간 (일봉만, 차트의 회색 띠)
// 급락 저점은 꼬리 끝(low)~몸통 아래(top), 직전 고점은 몸통 위(low)~꼬리 끝(top)
export interface RetestZone {
  date: string;
  low: number;
  top: number;
}

// 고른 날짜의 신호에 붙은 무효선 (일봉만, 표시 전용 - 신호 개수와 위험 단계에 안 들어간다)
export interface InvalidationLine {
  price: number;
  end: string;       // 무효된 날. 안 깨졌으면 20봉째, 캔들이 모자라면 마지막 캔들
  broken: boolean;   // end에서 무효됐는지 - 이후 캔들을 보는 값이라 차트에만 쓴다
}

// 앱이 제안하는 존(저장 전). 뜻은 존과 같다: price1=상단, price2=하단
export interface ZoneSuggestion {
  time1: string;
  price1: number;
  time2: string;
  price2: number;
}

// 롱 진행선 하나 (일봉만, 표시 전용): 롱 신호에 사서 숏 신호마다 1/3씩 판다고 볼 때의 시작과 끝
export interface LongRun {
  start: string;
  sells: string[];   // 1/3씩 판 날
  end: string;       // 끝난 날. 진행 중(open)이면 마지막 캔들
  status: "done" | "stopped" | "open";
}

export interface DashboardResponse {
  candles: Candle[];
  date_range: DateRange;
  signals: Record<string, SignalItem[]>;
  trend_by_date?: Record<string, TrendName>;                    // 일봉만
  risk_by_date?: Record<string, Record<Direction, RiskInfo>>;   // 일봉만
  double_pattern_by_date?: Record<string, Partial<Record<Direction, string>>>;   // 일봉만: 표시 문구(개수 제외)
  double_pattern_lines?: DoublePatternLine[];                   // 일봉만
  ema_cross_by_date?: Record<string, EmaCross[]>;               // 일봉만: 표시할 것이 있는 날만
  crash_low_by_date?: Record<string, RetestZone>;               // 일봉만: 급락 저점 재방문을 개수에 센 날만
  prior_high_by_date?: Record<string, RetestZone>;              // 일봉만: 직전 고점 재방문을 개수에 센 날만
  invalidated_by_date?: Record<string, string[]>;               // 일봉만: 무효된 날의 문구
  rsi2_end_by_date?: Record<string, string>;                    // 일봉만: RSI2 눌림이 끝난 날의 문구
  invalidation_lines_by_date?: Record<string, InvalidationLine[]>;   // 일봉만: 신호 날짜별 차트 선
  divergence_markers: DivergenceMarker[];
  manual_lines: ManualLine[];
  zone_suggestions?: ZoneSuggestion[] | null;                   // 일봉만: 서버에서 기능을 끄면 null
  long_runs?: LongRun[] | null;                                 // 일봉만: 서버에서 기능을 끄면 null
}

export type DrawMode = "select" | "horizontal" | "trend" | "zone";

// --- 매매 계획/기록(기능 2, Phase 2-1) - backend/app/schemas/trades.py 대응 ---

export type TradeStatus = "draft" | "open" | "closed";
export type ExitReason = "tp" | "sl" | "invalidation" | "manual";

export interface ExitItem {
  price: number;
  weight: number;
  realized_pnl: number;
}

export interface TradePlanInput {
  direction: Direction;
  entry_rationale?: string | null;
  signal_tags: string[];
  invalidation_note?: string | null;
  invalidation_price?: number | null;
  stop_loss?: number | null;
  entries: PriceWeightItem[];
  take_profits: PriceWeightItem[];
  margin?: number | null;
  leverage?: number | null;
}

export interface TradeCloseInput {
  exits: ExitItem[];
  exit_reason: ExitReason;
  exit_memo?: string | null;
}

export interface Trade {
  id: number;
  status: TradeStatus;
  direction: Direction;

  entry_rationale: string | null;
  signal_tags: string[];
  invalidation_note: string | null;
  invalidation_price: number | null;
  stop_loss: number | null;
  entries: PriceWeightItem[];
  take_profits: PriceWeightItem[];
  margin: number | null;
  leverage: number | null;
  avg_entry: number | null;
  quantity: number | null;
  risk_amount: number | null;
  planned_at: string;

  exits: ExitItem[] | null;
  exit_reason: ExitReason | null;
  exit_memo: string | null;
  realized_pnl_total: number | null;
  realized_r: number | null;
  closed_at: string | null;
}

// --- 시장 상태(상승/하락/횡보, 차트 배경 음영 전용) - backend/app/schemas/market_state.py 대응 ---
// 신호가 아니다(롱/숏 카운트와 무관). 상태/사유는 서버가 EMA9/20/50과 종가로 판정한다.

export type MarketStateName = "상승" | "하락" | "횡보";
export type MarketStateReason = "A" | "BC" | "없음";

export interface MarketStateRow {
  date: string;
  state: MarketStateName | null;       // null = 데이터 부족(EMA50이 아직 없는 앞 49봉)
  reason: MarketStateReason | null;
  a: boolean;                          // A: EMA 꼬임
  b: boolean;                          // B: |EMA9-EMA50|이 N봉 전보다 줄어듦
  c: boolean;                          // C: 최근 N봉 종가-EMA9 교차 횟수 >= K
  gap_now: number | null;              // |EMA9-EMA50| 오늘
  gap_prev: number | null;             // |EMA9-EMA50| N봉 전
  cross_count: number | null;          // 최근 N봉 교차 횟수
}

export interface MarketStateBlock {
  start: string;
  end: string;
  length: number;
  reason: "A" | "BC";
}

export interface MarketStateResponse {
  params: { n: number; k: number };
  counts: Record<string, number>;
  candles: MarketStateRow[];
  blocks: MarketStateBlock[];
}
