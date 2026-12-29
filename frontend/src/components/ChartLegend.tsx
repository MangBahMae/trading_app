import type { Candle, Timeframe } from "../types";
import styles from "./ChartLegend.module.css";

// 둘째 줄에 값을 보여줄 지표(켜 둔 것만 넘긴다)
export interface LegendIndicator {
  key: "ema9" | "ema20" | "ema50" | "ema200" | "rsi";
  label: string;
  color: string;
}

// 범례에 보여줄 캔들의 위치: crosshair가 가리키는 캔들 -> 없으면 선택한 캔들 -> 없으면 마지막 캔들. 캔들이 없으면 -1.
export function pickLegendIndex(candles: Candle[], hoverDate: string | null, selectedDate: string | null): number {
  for (const date of [hoverDate, selectedDate]) {
    const index = date === null ? -1 : candles.findIndex((c) => c.date === date);
    if (index >= 0) return index;
  }
  return candles.length - 1;
}

const fmt = (n: number) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtShort = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 0 });   // EMA와 폰의 가격: 정수로
const fmtRsi = (n: number) => n.toFixed(1);

// 바로 앞 캔들의 종가에서 이 캔들의 종가까지의 등락률. 첫 캔들은 없다.
function changePct(candle: Candle, previous: Candle | undefined): string | null {
  if (!previous) return null;
  const change = (candle.close / previous.close - 1) * 100;
  return `${change < 0 ? "-" : "+"}${Math.abs(change).toFixed(2)}%`;
}

interface Props {
  docked?: boolean;
  timeframe: Timeframe;
  candles: Candle[];
  hoverDate?: string | null;
  selectedDate: string | null;
  indicators: LegendIndicator[];
}

// 차트 왼쪽 위에 겹쳐 놓는 범례: 1줄 종목과 시/고/저/종, 앞 캔들 종가 대비 등락률. 2줄 켜 둔 지표의 이름과 값.
// 폰에서는 캔들을 가리지 않게 겹치지 않고 차트 위에 따로 놓는다(CSS). 마우스는 전부 통과시킨다.
export default function ChartLegend({ timeframe, candles, hoverDate = null, selectedDate, indicators, docked }: Props) {
  const index = pickLegendIndex(candles, hoverDate, selectedDate);
  const candle = index >= 0 ? candles[index] : null;
  const change = candle && changePct(candle, candles[index - 1]);
  return (
    <div className={docked ? `${styles.legend} ${styles.docked}` : styles.legend}>
      <div className={styles.row} data-testid="chart-legend-ohlc" data-date={candle?.date}>
        <strong className={styles.symbol}>BTCUSDT · {timeframe}</strong>
        {candle && ([["시", candle.open], ["고", candle.high], ["저", candle.low], ["종", candle.close]] as const).map(([label, value]) => (
          <span key={label} className={styles.field}>
            <span className={styles.fieldLabel}>{label}</span>
            <span className={candle.close >= candle.open ? styles.up : styles.down} data-short={fmtShort(value)}>{fmt(value)}</span>
          </span>
        ))}
        {change && <span className={`${styles.change} ${change.startsWith("-") ? styles.down : styles.up}`}>{change}</span>}
      </div>
      {candle && indicators.length > 0 && (
        <div className={styles.row} data-testid="chart-legend-indicators">
          {indicators.map(({ key, label, color }) => {
            const value = candle[key];
            return <span key={key} style={{ color }}>{label} {value === null ? "-" : key === "rsi" ? fmtRsi(value) : fmtShort(value)}</span>;
          })}
        </div>
      )}
    </div>
  );
}
