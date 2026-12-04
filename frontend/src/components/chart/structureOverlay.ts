import type { IChartApi } from "lightweight-charts";
import type { Bar } from "./chartLogic";

export interface StructurePoint {
  date: string;
  price: number;
}

export interface StructureAnnotation {
  pivot_date: string;
  samples: StructurePoint[]; // 바닥은 각 봉의 저가, 천장은 고가
}

export const STRUCTURE_NAMES = {
  double_bottom: "더블바텀", double_top: "더블탑",
  triple_bottom: "트리플바텀", triple_top: "트리플탑",
  rounded_bottom: "둥근 바닥", rounded_top: "둥근 천장",
} as const;

export const STRUCTURE_STAGES = {
  watch: "관찰", structure: "구조 확인", candidate: "후보", invalidated: "무효", expired: "만료",
} as const;

export interface StructureOverlay {
  event_id: string;
  source_event_id: string;
  structure_id: string;
  pattern: keyof typeof STRUCTURE_NAMES;
  direction: "long" | "short";
  stage: keyof typeof STRUCTURE_STAGES;
  active: boolean;
  representative: boolean;
  occurred_on: string;
  body: StructurePoint[];
  annotation_curves?: StructureAnnotation[];
  neckline: StructurePoint;
  confirmed: StructurePoint | null;
  retest: StructurePoint | null;
}

export interface StructureSnapshot {
  asOf: string;
  item: StructureOverlay;
}

// 다른 날짜·시간봉을 조회하는 동안 이전 응답이 차트에 남지 않게 한다.
export function currentStructure(snapshot: StructureSnapshot | null | undefined, selected: string | null, stepDays: number) {
  return stepDays === 1 && snapshot?.asOf === selected ? snapshot : null;
}

// 사용자가 구간 확대를 눌렀을 때만 두 축을 맞춘다. 평소의 수동 가격축과 스크롤은 보존한다.
export function focusStructure(chart: IChartApi, bars: readonly Pick<Bar, "time">[], first: string, last: string, asOf: string) {
  const start = bars.findIndex(bar => bar.time >= first);
  const end = bars.findIndex(bar => bar.time === last);
  if (start < 0 || end < start || last > asOf) return;
  const pad = Math.max(4, Math.ceil((end - start) * 0.15));
  const next = bars.findIndex(bar => bar.time > asOf);
  // 이후 봉이 있으면 그 가격이 선택일의 확대 범위를 누르지 않게 한다. 최신 봉 뒤의 빈 여백은 유지한다.
  const to = next < 0 ? end + pad : Math.min(end + pad, next - 1);
  chart.priceScale("right").applyOptions({ autoScale: true });
  chart.timeScale().setVisibleLogicalRange({ from: start - pad, to });
}
