import type { ReactNode } from "react";
import type { Candle, Timeframe } from "../types";
import styles from "./ChartLegend.module.css";

export interface LegendToggle {
  key: string;
  label: string;       // 접근성 이름이자 화면 글자 (예: "EMA20")
  color: string;
  active: boolean;
  onToggle: () => void;
  experimental?: boolean;
}

// 범례에 보여줄 캔들: crosshair가 가리키는 캔들 -> 없으면 선택한 캔들 -> 없으면 마지막 캔들.
export function pickLegendCandle(
  candles: Candle[], hoverDate: string | null, selectedDate: string | null,
): Candle | null {
  const byDate = (d: string | null) => (d === null ? undefined : candles.find((c) => c.date === d));
  return byDate(hoverDate) ?? byDate(selectedDate) ?? candles[candles.length - 1] ?? null;
}

const ONE_PHONE_ROW = 5;   // 폰에서 버튼을 줄이지 않고 한 줄에 넣을 수 있는 개수
const fmt = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });
const fmtShort = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 0 });   // 폰: 한 줄에 맞게 정수로 (CSS가 바꿔 보여준다)

function Eye({ open }: { open: boolean }) {
  return (
    <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 10s3.2-5.5 8-5.5S18 10 18 10s-3.2 5.5-8 5.5S2 10 2 10z" />
      {open ? <circle cx="10" cy="10" r="2.4" /> : <line x1="3.5" y1="16.5" x2="16.5" y2="3.5" />}
    </svg>
  );
}

function LegendButton({ toggle }: { toggle: LegendToggle }) {
  return <button type="button" role="checkbox" aria-checked={toggle.active} aria-label={toggle.label}
    className={toggle.active ? styles.toggleOn : styles.toggleOff} onClick={toggle.onToggle}>
    <span className={styles.swatch} style={{ background: toggle.color }} />
    <span className={styles.toggleText}>{toggle.label}</span>
    <Eye open={toggle.active} />
  </button>;
}

export function ExperimentControls({ toggles, children }: { toggles: LegendToggle[]; children?: ReactNode }) {
  return <details className={styles.experiments}>
    <summary>실험 패널</summary>
    <div className={styles.menu}>
      {toggles.map((toggle) => <LegendButton key={toggle.key} toggle={toggle} />)}
      {children}
    </div>
  </details>;
}

interface Props {
  docked?: boolean;
  timeframe: Timeframe;
  candle: Candle | null;
  toggles: LegendToggle[];
  extra?: ReactNode; // 토글 줄 끝에 붙는 추가 컨트롤 (횡보 음영의 N/K 입력칸 등)
}

// 차트 왼쪽 위에 겹쳐 놓는 범례: 1줄 시/고/저/종, 2줄 지표 토글(색 + 눈 아이콘).
// 폰에서는 캔들을 가리지 않게 겹치지 않고 차트 위에 따로 놓는다(CSS).
// 겹침 영역은 마우스를 통과시키고(차트 조작을 막지 않도록) 토글/입력칸만 클릭을 받는다.
export default function ChartLegend({ timeframe, candle, toggles, extra, docked }: Props) {
  const up = candle ? candle.close >= candle.open : true;
  return (
    <div className={docked ? `${styles.legend} ${styles.docked}` : styles.legend}>
      <div className={styles.ohlc} data-testid="chart-legend-ohlc">
        <strong>BTCUSDT · {timeframe}</strong>
        {candle ? (
          <>
            <span className={styles.date}>{candle.date}</span>
            {([["시", candle.open], ["고", candle.high], ["저", candle.low], ["종", candle.close]] as const).map(
              ([label, value]) => (
                <span key={label} className={styles.field}>
                  <span className={styles.fieldLabel}>{label}</span>
                  <span className={up ? styles.up : styles.down} data-short={fmtShort(value)}>{fmt(value)}</span>
                </span>
              ),
            )}
          </>
        ) : (
          <span className={styles.fieldLabel}>-</span>
        )}
      </div>
      <div className={toggles.length > ONE_PHONE_ROW ? `${styles.toggles} ${styles.manyToggles}` : styles.toggles}>
        {toggles.map((toggle) => <LegendButton key={toggle.key} toggle={toggle} />)}
        {extra}
      </div>
    </div>
  );
}
