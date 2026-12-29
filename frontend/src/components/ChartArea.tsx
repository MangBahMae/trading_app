import { useState } from "react";
import type { ComponentProps, ReactNode } from "react";
import type { Candle, Timeframe } from "../types";
import TvChart from "./chart/TvChart";
import ChartLegend, { type LegendIndicator } from "./ChartLegend";
import styles from "./ChartArea.module.css";

type ChartProps = Omit<ComponentProps<typeof TvChart>, "height" | "onCrosshairDate">;

interface Props {
  chartProps: ChartProps;
  candles: Candle[];          // 범례가 값을 찾는 캔들들
  timeframe: Timeframe;
  selectedDate: string | null;
  indicators: LegendIndicator[];
  dockLegend?: boolean;
  hint?: ReactNode;           // 차트 아래쪽의 작은 안내 상자 (그리는 중, 1W)
}

// 차트 + 왼쪽 위 오버레이 범례 + 아래쪽 안내. crosshair 날짜 상태를 여기에 가둬서 마우스를 움직일 때
// 페이지(SignalScanner) 전체가 다시 그려지지 않게 한다.
export default function ChartArea({ chartProps, candles, timeframe, selectedDate, indicators, dockLegend, hint }: Props) {
  const [hoverDate, setHoverDate] = useState<string | null>(null);
  return (
    <div className={styles.area}>
      <ChartLegend timeframe={timeframe} candles={candles} hoverDate={hoverDate} selectedDate={selectedDate} indicators={indicators} docked={dockLegend} />
      <div className={styles.plot}>
        <TvChart {...chartProps} onCrosshairDate={setHoverDate} />
        {hint && <div className={styles.hint}>{hint}</div>}
      </div>
    </div>
  );
}
