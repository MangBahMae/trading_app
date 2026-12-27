// Shift + 클릭 등락률 재기 - 계산, 문구, 숫자 상자 자리, 클릭 상태를 차트 없이 테스트할 수 있게 모아 둔다.
// 그리기는 MeasurePrimitive.ts, 차트와의 연결은 TvChart.tsx가 맡는다. 잰 것은 저장하지 않는다.
import { dateToDayNumber, dateToLogical, type BarIndex } from "./timeAxis";

export interface MeasurePoint {
  time: string;    // 캔들 칸의 날짜(미래 빈 공간 포함)
  price: number;   // 마우스 높이의 가격 그대로 (0보다 크다)
}

export interface MeasureRange {
  start: MeasurePoint;
  end: MeasurePoint;
}

export interface MeasureStats {
  change: number;      // 끝 가격 - 시작 가격
  changePct: number;   // 시작 가격 대비(%)
  bars: number;        // 끝 칸 - 시작 칸 (왼쪽으로 재면 음수)
  days: number;
  volume: number;      // 두 끝을 포함한 캔들의 거래량 합 (캔들이 없는 미래는 빼고)
}

export function measureStats(
  { start, end }: MeasureRange, index: BarIndex, candles: readonly { volume: number }[],
): MeasureStats | null {
  const from = dateToLogical(index, start.time), to = dateToLogical(index, end.time);
  const fromDay = dateToDayNumber(start.time), toDay = dateToDayNumber(end.time);
  if (from === null || to === null || fromDay === null || toDay === null || start.price <= 0 || end.price <= 0) return null;
  const change = end.price - start.price;
  return {
    change,
    changePct: change / start.price * 100,
    bars: Math.round(to) - Math.round(from),
    days: toDay - fromDay,
    volume: candles.slice(Math.round(Math.min(from, to)), Math.round(Math.max(from, to)) + 1)
      .reduce((sum, candle) => sum + candle.volume, 0),
  };
}

// 부호는 반올림한 값으로 정한다 - "+0.00"이나 "-0.00"이 나오지 않게.
function signed(value: number): string {
  const digits = Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${Number(value.toFixed(2)) === 0 ? "" : value > 0 ? "+" : "-"}${digits}`;
}

const VOLUME_UNITS = ["", "K", "M", "B"];

function formatVolume(volume: number): string {
  let value = volume, unit = 0;
  while (Number(value.toFixed(2)) >= 1000 && unit < VOLUME_UNITS.length - 1) {
    value /= 1000;
    unit += 1;
  }
  return `${value.toFixed(2)}${VOLUME_UNITS[unit]}`;
}

// 숫자 상자의 세 줄
export function measureTexts(stats: MeasureStats): string[] {
  return [
    `${signed(stats.change)} (${signed(stats.changePct)}%)`,
    `${stats.bars}봉, ${stats.days}일`,
    `거래량 ${formatVolume(stats.volume)}`,
  ];
}

const LABEL_GAP_PX = 8;      // 네모와 숫자 상자 사이
const LABEL_MARGIN_PX = 4;   // 차트 가장자리와의 최소 간격
const LABEL_TOP_PX = 58;     // 위쪽은 차트 위에 겹쳐 있는 범례 두 줄(ChartLegend) 아래까지만

export interface Size { width: number; height: number }

// 숫자 상자의 왼쪽 위 자리: 오르면 네모 위, 내리면 네모 아래의 가운데. 차트 밖으로 나가면 안쪽으로 옮긴다.
export function measureLabelPosition(
  box: { left: number; right: number; top: number; bottom: number }, rising: boolean, label: Size, pane: Size,
): { x: number; y: number } {
  const inside = (value: number, size: number, limit: number, min = LABEL_MARGIN_PX) =>
    Math.max(min, Math.min(value, limit - size - LABEL_MARGIN_PX));
  return {
    x: inside((box.left + box.right - label.width) / 2, label.width, pane.width),
    y: inside(rising ? box.top - LABEL_GAP_PX - label.height : box.bottom + LABEL_GAP_PX, label.height, pane.height, LABEL_TOP_PX),
  };
}

export interface ScreenPoint { x: number; y: number }

interface MeasureHost {
  pointAt: (p: ScreenPoint) => MeasurePoint | null;   // 잴 수 없는 자리(첫 캔들 왼쪽, 가격 0 이하)면 null
  onChange: (range: MeasureRange | null) => void;     // 네모를 다시 그린다. null이면 지운다
  setChartLocked: (locked: boolean) => void;          // true인 동안 차트를 끌거나 확대할 수 없다
}

// 클릭 상태: 없음 -> (Shift + 누름) 재는 중 -> (클릭 또는 끌었다 놓음) 고정 -> (클릭) 없음.
// Shift로 누른 것만 차트에 넘기지 않는다. 그냥 누른 것은 차트를 끌어 옮기는 것일 수 있어 넘기고, 안 움직이고 놓았을 때만 클릭으로 본다.
export function createMeasureTool(host: MeasureHost, dragThresholdPx: number) {
  let phase: "idle" | "measuring" | "fixed" = "idle";
  let range: MeasureRange | null = null;
  // shift: Shift로 눌러 차트를 잠갔는지, second: 재는 중에 누른 끝점 클릭인지
  let press: { x: number; y: number; shift: boolean; second: boolean; moved: boolean } | null = null;

  function setRange(next: MeasureRange | null) {
    range = next;
    host.onChange(next);
  }

  function endPress() {
    if (press?.shift) host.setChartLocked(false);
    press = null;
  }

  function moveEnd(p: ScreenPoint): boolean {
    const end = host.pointAt(p);
    if (!end || !range) return false;
    setRange({ start: range.start, end });
    return true;
  }

  function trackPress(p: ScreenPoint) {
    if (press && Math.hypot(p.x - press.x, p.y - press.y) > dragThresholdPx) press.moved = true;
  }

  return {
    isActive: () => phase !== "idle",
    isMeasuring: () => phase === "measuring",

    // 왼쪽 버튼을 눌렀을 때. true면 이 누름을 차트에 넘기지 않는다.
    down(p: ScreenPoint, shift: boolean): boolean {
      endPress();
      if (!shift && phase === "idle") return false;
      press = { ...p, shift, second: phase === "measuring", moved: false };
      if (!shift) return false;
      host.setChartLocked(true);
      if (phase !== "measuring") {
        const start = host.pointAt(p);
        if (start) {
          phase = "measuring";
          setRange({ start, end: start });
        }
      }
      return true;
    },

    move(p: ScreenPoint) {
      trackPress(p);
      if (phase === "measuring") moveEnd(p);
    },

    up(p: ScreenPoint) {
      trackPress(p);
      const released = press;
      endPress();
      if (!released) return;
      const { shift, second, moved } = released;
      if (phase === "measuring") {
        const setsEnd = shift ? second || moved : !moved;   // 시작점을 누른 채 안 움직이고 놓으면 계속 잰다
        if (setsEnd && moveEnd(p)) phase = "fixed";         // 잴 수 없는 자리면 무시하고 계속 잰다
      } else if (phase === "fixed" && !shift && !moved) {
        this.clear();
      }
    },

    // 누른 채로 창을 벗어나는 등 놓는 것을 못 받을 때: 차트 잠금만 푼다.
    cancelPress: endPress,

    clear() {
      endPress();
      if (phase === "idle") return;
      phase = "idle";
      setRange(null);
    },
  };
}

export type MeasureTool = ReturnType<typeof createMeasureTool>;
