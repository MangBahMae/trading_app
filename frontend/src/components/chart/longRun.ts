// 롱 진행선의 굵기, 글자, 글자 자리 - 차트 없이 테스트할 수 있게 모아 둔다. 그리기는 LongRunPrimitive.ts가 맡는다.
import type { Candle, LongRun } from "../../types";

export const SELL_PARTS = 3;                       // 서버(long_runs.SELL_PARTS)와 같다
export const RUN_WIDTHS_PX = [4, 2.5, 1.5];        // 판 횟수(0, 1, 2)마다의 선 굵기 (진행 중, 캔들 위)
export const PAST_RUN_WIDTHS_PX = [12, 8, 4];           // 끝난 것의 띠 굵기 (거래량 위)
export const MIN_NUMBER_SPACING_PX = 5;            // 캔들 간격이 이보다 좁으면 숫자가 겹쳐서 숨긴다

// 차트에 넘기는 진행선. label: 진행 중인 것에만 붙는 글자
export type ChartLongRun = LongRun & { label?: string };

function formatPct(value: number): string {
  const digits = Math.abs(value).toFixed(1);
  return `${Number(digits) === 0 ? "" : value > 0 ? "+" : "-"}${digits}%`;
}

// "롱 진행 중 · 6일째 · +2.1% · 남은 2/3". 시작한 날이 1일째, %는 시작한 날 종가에서 마지막 종가까지다.
// candles는 화면에 보이는 기간이 아니라 전체여야 한다(시작한 날이 화면 밖일 수 있다).
export function openRunLabel(run: LongRun, candles: readonly Pick<Candle, "date" | "close">[]): string | undefined {
  const start = candles.findIndex((candle) => candle.date === run.start);
  if (run.status !== "open" || start < 0) return undefined;
  const change = (candles[candles.length - 1].close / candles[start].close - 1) * 100;
  return `롱 진행 중 · ${candles.length - start}일째 · ${formatPct(change)} · 남은 ${SELL_PARTS - run.sells.length}/${SELL_PARTS}`;
}

export function chartLongRuns(runs: readonly LongRun[], candles: readonly Candle[]): ChartLongRun[] {
  return runs.map((run) => ({ ...run, label: openRunLabel(run, candles) }));
}

// 이 캔들에서 다음 캔들로 가는 선의 굵기. 파는 날까지는 앞 굵기이고, 그다음부터 얇아진다.
export function runWidth(run: LongRun, date: string, widths: readonly number[] = RUN_WIDTHS_PX): number {
  const sold = run.sells.filter((day) => day <= date).length;
  return widths[Math.min(sold, widths.length - 1)];
}

export interface TextBox { x: number; y: number; width: number; height: number }   // 왼쪽 위 기준

const overlaps = (a: TextBox, b: TextBox) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

// 앞에 놓은 숫자와 겹치면 뒤 숫자를 그 위로 올린다.
export function raiseAbove(box: TextBox, placed: readonly TextBox[]): TextBox {
  let raised = box;
  for (let hit = placed.find((other) => overlaps(raised, other)); hit; hit = placed.find((other) => overlaps(raised, other))) {
    raised = { ...raised, y: hit.y - raised.height };
  }
  return raised;
}

const LABEL_GAP_PX = 8;
const LABEL_MARGIN_PX = 4;
const LABEL_TOP_PX = 60;     // 위쪽은 차트 위에 겹쳐 있는 범례 두 줄(ChartLegend) 아래까지만

// 진행 중 글자의 자리: 마지막 캔들 오른쪽. 자리가 없으면 차트 안쪽으로 옮기고, 그 자리의 캔들과 숫자를 가리지 않게 위로(안 되면 아래로) 비킨다.
// bars: 캔들과 판 날 숫자마다의 x와 위/아래 높이(화면 좌표), y: 마지막 캔들의 선 높이
export function openLabelBox(
  last: { x: number; y: number }, size: { width: number; height: number }, bars: readonly { x: number; high: number; low: number }[],
  chart: { width: number; height: number },
): TextBox {
  const right = last.x + LABEL_GAP_PX;
  if (right + size.width <= chart.width - LABEL_MARGIN_PX) return { ...size, x: right, y: last.y - size.height / 2 };
  const x = Math.max(LABEL_MARGIN_PX, chart.width - LABEL_MARGIN_PX - size.width);
  const covered = bars.filter((bar) => bar.x >= x - LABEL_MARGIN_PX && bar.x <= x + size.width + LABEL_MARGIN_PX);
  const above = Math.min(last.y, ...covered.map((bar) => bar.high)) - LABEL_GAP_PX - size.height;
  const below = Math.max(last.y, ...covered.map((bar) => bar.low)) + LABEL_GAP_PX;
  return { ...size, x, y: above >= LABEL_TOP_PX ? above : Math.min(below, chart.height - LABEL_MARGIN_PX - size.height) };
}
