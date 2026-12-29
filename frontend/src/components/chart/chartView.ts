// 차트의 세로 배치(캔들/거래량/RSI 자리), 가격 눈금 글자, 처음 보이는 범위의 계산. 차트 객체 없이 테스트한다.
import { TickMarkType, type BusinessDay } from "lightweight-charts";
import { VOLUME_TOP_WITH_ANNOTATIONS } from "./StructurePrimitive";

export interface ScaleMargins { top: number; bottom: number }

// RSI가 켜져 있을 때: 위에서부터 캔들 / 거래량 / RSI
const PRICE_WITH_RSI: ScaleMargins = { top: 0.05, bottom: 0.51 };
const VOLUME_WITH_RSI: ScaleMargins = { top: 0.55, bottom: 0.25 };
export const RSI_MARGINS: ScaleMargins = { top: 0.78, bottom: 0.02 };

// RSI가 꺼져 있을 때: 캔들이 거래량 바로 위까지, 거래량은 맨 아래 20%
const VOLUME_HEIGHT_RATIO = 0.2;
const PRICE_VOLUME_GAP = 0.06;   // 캔들과 거래량 사이. 가운데에 지난 롱 진행 기록 띠가 들어간다(꺼 두어도 자리는 그대로)
const PRICE_TOP_WITHOUT_RSI = 0.08;   // PC에서 차트 위에 겹치는 범례 두 줄 자리

// hasCurves: 구조 주석이 있으면 저가 밑에 곡선을 그릴 틈을 둔다(RSI가 꺼져 있으면 이미 틈이 있다)
// band: 지난 롱 진행 기록 띠의 가운데 높이(차트 높이에 대한 비율) - 거래량 바로 위
export function paneLayout(rsiVisible: boolean, hasCurves = false): { price: ScaleMargins; volume: ScaleMargins; band: number } {
  const price = rsiVisible ? PRICE_WITH_RSI : { top: PRICE_TOP_WITHOUT_RSI, bottom: VOLUME_HEIGHT_RATIO + PRICE_VOLUME_GAP };
  const volume = !rsiVisible ? { top: 1 - VOLUME_HEIGHT_RATIO, bottom: 0 }
    : hasCurves ? { ...VOLUME_WITH_RSI, top: VOLUME_TOP_WITH_ANNOTATIONS } : VOLUME_WITH_RSI;
  return { price, volume, band: volume.top - PRICE_VOLUME_GAP / 2 };
}

// 소수점 없이 쉼표를 넣는다. 가격은 0보다 작을 수 없으므로 캔들 아래 여백에 걸리는 음수 눈금은 비워 둔다.
export const PRICE_MIN_MOVE = 1;
export function formatPrice(price: number): string {
  return price <= -PRICE_MIN_MOVE / 2 ? "" : Math.round(Math.max(price, 0)).toLocaleString("en-US");
}

// 시간축 글자: 달이 바뀌는 자리에 "11월", 해가 바뀌는 자리에 "2026년". 날짜(일) 눈금은 비워 둔다 - 날짜는 십자선이 알려준다.
export function formatTimeTick(time: unknown, type: TickMarkType): string {
  const [year, month] = typeof time === "string" ? time.split("-").map(Number)
    : [(time as BusinessDay).year, (time as BusinessDay).month];
  return type === TickMarkType.Year ? `${year}년` : type === TickMarkType.Month ? `${month}월` : "";
}

// 데이터는 항상 전부 넣고, 처음에는 마지막 이만큼만 보여준다. 끌거나 축소하면 더 앞이 보인다.
export const INITIAL_VISIBLE_BARS = 260;

// 마지막 캔들 오른쪽 빈 공간(봉 수). 봉이 적으면 빈 공간이 절반을 차지하지 않게 줄인다.
const RIGHT_OFFSET_BARS = 45;
const MAX_RIGHT_OFFSET_RATIO = 0.25;
export function rightOffsetBars(barCount: number): number {
  return Math.min(RIGHT_OFFSET_BARS, Math.ceil(barCount * MAX_RIGHT_OFFSET_RATIO));
}

// 차트 라이브러리는 기본으로 봉 간격을 0.5px 밑으로 줄이지 않아, 축소해도 첫 캔들까지 다 안 들어간다.
// 전체가 들어갈 만큼만 하한을 낮춘다(가격축 폭을 빼지 않은 너비라 여유 있게 절반으로 잡는다).
const DEFAULT_MIN_BAR_SPACING = 0.5;
const FIT_SLACK = 0.5;
export function minBarSpacing(widthPx: number, barCount: number): number {
  if (widthPx <= 0 || barCount <= 0) return DEFAULT_MIN_BAR_SPACING;
  return Math.min(DEFAULT_MIN_BAR_SPACING, (widthPx * FIT_SLACK) / (barCount + rightOffsetBars(barCount)));
}

// 처음 화면의 논리 범위. 왼쪽은 첫 봉이 잘리지 않게 반 칸 여유를 둔다.
const LEFT_PAD_BARS = 0.5;
export function initialRange(barCount: number): { from: number; to: number } {
  const visible = Math.min(barCount, INITIAL_VISIBLE_BARS);
  return { from: barCount - visible - LEFT_PAD_BARS, to: barCount - 1 + rightOffsetBars(visible) };
}

// 지금 화면이 처음 화면 그대로인지(확대/이동하지 않은 상태인지) - 크기가 바뀔 때 다시 맞출지 정한다.
// 가격축 글자 너비가 바뀌면 몇 봉은 밀리므로 여유를 둔다.
const FIT_TOLERANCE_BARS = 5;
export function showsInitialRange(range: { from: number; to: number } | null, barCount: number): boolean {
  if (!range || barCount === 0) return false;
  const initial = initialRange(barCount);
  return Math.abs(range.from - initial.from) <= FIT_TOLERANCE_BARS && Math.abs(range.to - initial.to) <= FIT_TOLERANCE_BARS;
}
