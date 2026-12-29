// 차트 전용 색 - 색 리터럴을 한 곳에 모아 차트/프리미티브/오버레이가 같은 값을 쓴다.
// (CSS 쪽 색은 index.css의 변수를 쓴다. 둘 다 크림색 밝은 바탕에 맞춘 값이다.)
const UP = "#1f7a4d";
const DOWN = "#c23b34";
const INK = "#1b1a17";
const MUTED = "#5c584d";

export const THEME = {
  background: "#f6f3ea",
  text: INK,
  grid: "#e4dfd0",
  border: INK,
  watermark: "#ebe6d8",
  crosshair: MUTED,

  up: UP,
  down: DOWN,
  // 거래량은 연하게, 고른 날짜만 진하게
  volumeUp: "rgba(31, 122, 77, 0.45)",
  volumeDown: "rgba(194, 59, 52, 0.45)",
  volumeSelectedUp: "rgba(31, 122, 77, 0.85)",
  volumeSelectedDown: "rgba(194, 59, 52, 0.85)",
  selectedDay: "rgba(27, 26, 23, 0.07)",   // 고른 날짜의 캔들 뒤에 까는 세로 띠

  ema9: "#2f80c9",
  ema20: "#b5730e",
  ema50: "#6a4fc4",
  ema200: INK,
  rsi: "#7a3fa8",
  rsiGuide: "#8c8571",   // 70선, 30선

  horizontalLine: "#2f6fd0",
  horizontalLineSelected: "#1b4488",
  trendLine: DOWN,
  trendLineSelected: "#86231d",
  handleFill: "#fffdf6",
  handleStroke: "#2f6fd0",

  // suggested*: 저장 전의 제안 존. 같은 색을 더 연하게
  zone: {
    below: {
      fill: "rgba(31, 122, 77, 0.13)", border: "rgba(31, 122, 77, 0.8)",
      suggestedFill: "rgba(31, 122, 77, 0.06)", suggestedBorder: "rgba(31, 122, 77, 0.45)",
    },
    above: {
      fill: "rgba(194, 59, 52, 0.13)", border: "rgba(194, 59, 52, 0.8)",
      suggestedFill: "rgba(194, 59, 52, 0.06)", suggestedBorder: "rgba(194, 59, 52, 0.45)",
    },
    inside: {
      fill: "rgba(138, 109, 0, 0.13)", border: "rgba(138, 109, 0, 0.8)",
      suggestedFill: "rgba(138, 109, 0, 0.06)", suggestedBorder: "rgba(138, 109, 0, 0.45)",
    },
  },
  doublePattern: { long: "#1d6fa5", short: "#b5730e" },   // 더블바텀 파랑, 더블탑 주황
  emaCross: { golden: UP, dead: DOWN },   // 크로스 예고 점선
  retestZone: "rgba(27, 26, 23, 0.08)",   // 재방문 구간(급락 저점, 직전 고점) 띠: 흐린 회색
  invalidation: "#8a6d00",   // 무효선과 ✕: 짙은 노랑
  longRun: { line: "#b8468c", stop: INK, labelFill: "#fbeef6", labelText: "#8a2c66" },   // 롱 진행선: 분홍, 손절 ✕는 검정
  marketState: { A: "rgba(92, 88, 77, 0.14)", BC: "rgba(47, 111, 208, 0.13)" },

  preview: {
    horizontal: "rgba(47, 111, 208, 0.75)",
    trend: "rgba(194, 59, 52, 0.75)",
    zoneFill: "rgba(47, 111, 208, 0.1)",
    zoneBorder: "rgba(47, 111, 208, 0.8)",
    firstPoint: "#b5730e",
    firstPointText: "#fffdf6",
  },

  // Shift + 클릭 등락률 재기: 오르거나 같으면 파랑, 내리면 빨강
  measure: {
    up: { fill: "rgba(47, 111, 208, 0.15)", strong: "#2a63ba" },
    down: { fill: "rgba(194, 59, 52, 0.15)", strong: "#b52f28" },
    text: "#fffdf6",
  },

  divergenceUp: UP,
  divergenceDown: DOWN,
  divergenceFallback: MUTED,
  divergenceConfirmed: INK,

  structureCurve: DOWN,
  structureNeckline: MUTED,

  // 도형 삭제 툴바 / 드래그 에러 박스 (DOM 오버레이)
  overlayBg: "#fffdf6",
  overlayBorder: "#b9b29d",
  overlayText: INK,
  overlayShadow: "0 2px 8px rgba(27, 26, 23, 0.18)",
  errorBg: "#f5dfd5",
  errorText: "#b52f28",
  errorBorder: "#b52f28",
} as const;

// 차트 캔버스 안의 글자. 화면 글꼴(index.css)과 같다.
export const CHART_FONT = '"IBM Plex Sans KR", sans-serif';
