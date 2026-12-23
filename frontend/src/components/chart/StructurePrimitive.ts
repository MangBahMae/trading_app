import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import { THEME } from "./chartTheme";
import type { Bar } from "./chartLogic";
import type { StructureOverlay, StructurePoint, StructureSnapshot } from "./structureOverlay";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];
type XY = { x: number; y: number };
type Wick = XY & { bodyY: number | null };

// 거래량 상단을 조금 내리면 가격축의 자동 범위를 바꾸지 않고 저가 밑에 곡선을 그릴 수 있다.
export const VOLUME_TOP_WITH_ANNOTATIONS = 0.58;
const WICK_GAP_PX = 7;
const BODY_GAP_PX = 4;
const MAX_WICK_GAP_PX = 20;

export function structureStyle(item: StructureOverlay) {
  if (!item.active) return { width: 1, dash: [2, 5], alpha: 0.4 };
  switch (item.stage) {
    case "candidate": return { width: 3, dash: [], alpha: 1 };
    case "structure": return { width: 2.5, dash: [], alpha: 0.94 };
    default: return { width: 2, dash: [5, 3], alpha: 0.82 };
  }
}

// 입구부터 실제 극점까지는 바깥쪽으로, 극점에서 출구까지는 안쪽으로만 진행한다.
// 양쪽에서 본 누적 극값을 겹치면 일시적인 꼬리 잡음이 추가 골·봉우리를 만들지 않는다.
function envelope(points: XY[], bottom: boolean): XY[] {
  const sign = bottom ? 1 : -1;
  let extreme = -Infinity;
  const outer = points.map(({ x, y }) => {
    extreme = Math.max(extreme, sign * y);
    return { x, y: extreme };
  });
  extreme = -Infinity;
  for (let i = points.length - 1; i >= 0; i--) {
    extreme = Math.max(extreme, sign * points[i].y);
    outer[i].y = sign * (Math.min(extreme, outer[i].y) + WICK_GAP_PX);
  }
  return outer;
}

// 단조 3차 Hermite 보간. 기울기의 부호가 바뀌거나 평평한 구간에서는 접선을 수평으로 둔다.
// 제어점의 x는 양 끝 사이 1/3, 2/3에 있어 시간 방향이 되돌아가지 않는다.
function strokeKnots(ctx: CanvasRenderingContext2D, knots: XY[]) {
  if (knots.length < 2) return;
  const slopes = knots.slice(1).map((p, i) => (p.y - knots[i].y) / (p.x - knots[i].x));
  const tangent = (i: number) => {
    if (i === 0) return slopes[0];
    if (i === slopes.length) return slopes[i - 1];
    const a = slopes[i - 1], b = slopes[i];
    return a * b > 0 ? 2 * a * b / (a + b) : 0;
  };
  ctx.beginPath();
  ctx.moveTo(knots[0].x, knots[0].y);
  for (let i = 1; i < knots.length; i++) {
    const left = knots[i - 1], right = knots[i];
    const third = (right.x - left.x) / 3;
    ctx.bezierCurveTo(left.x + third, left.y + tangent(i - 1) * third,
      right.x - third, right.y - tangent(i) * third, right.x, right.y);
  }
  ctx.stroke();
}

function strokeCurve(ctx: CanvasRenderingContext2D, wicks: Wick[], bottom: boolean) {
  const outer = envelope(wicks, bottom);
  const sign = bottom ? 1 : -1;
  let knots: XY[] = [];
  for (let i = 0; i < outer.length; i++) {
    const p = outer[i];
    // 큰 꼬리 잡음 때문에 봉에서 멀리 떠야 하는 곳은 주석을 끊는다.
    if (Math.abs(p.y - wicks[i].y) > MAX_WICK_GAP_PX) {
      strokeKnots(ctx, knots);
      knots = [];
      continue;
    }
    const prev = knots.at(-1);
    if (prev) {
      const a = wicks[i - 1].bodyY, b = wicks[i].bodyY;
      if (a !== null && b !== null) {
        // 각 몸통은 인접 봉 중심의 중간선을 넘지 않는다. 급경사에서 두 몸통의
        // 바깥 모서리를 지나도록 중간선에 제어점을 추가하되 양 끝의 높이 안에 둔다.
        const required = Math.max(sign * a, sign * b) + BODY_GAP_PX;
        if (required > Math.min(sign * p.y, sign * prev.y)) {
          knots.push({ x: (p.x + prev.x) / 2, y: sign * Math.max(required, sign * (p.y + prev.y) / 2) });
        }
      }
    }
    knots.push(p);
  }
  strokeKnots(ctx, knots);
}

// 시리즈에 붙는 읽기 전용 캔버스 레이어. 수동 도형의 선택/저장·가격축 자동 범위와 독립적이다.
export class StructurePrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private readonly snapshot: StructureSnapshot;
  private readonly showNeckline: boolean;
  private readonly firstBar: string;
  private readonly volumeTop: number;   // 곡선/넥라인이 거래량을 덮지 않게 자르는 높이(차트 높이 비율)
  private readonly bodyEdges: Map<string, number>;
  private readonly views: ISeriesPrimitivePaneView[] = [{
    zOrder: () => "normal",
    renderer: () => ({ draw: (target: DrawTarget) => this.draw(target) }),
  }];

  constructor(snapshot: StructureSnapshot, showNeckline: boolean, firstBar: string, bars: readonly Bar[] = [],
    volumeTop = VOLUME_TOP_WITH_ANNOTATIONS) {
    this.volumeTop = volumeTop;
    this.snapshot = snapshot;
    this.showNeckline = showNeckline;
    this.firstBar = firstBar;
    const edge = snapshot.item.direction === "long" ? Math.min : Math.max;
    this.bodyEdges = new Map(bars.map(bar => [bar.time, edge(bar.open, bar.close)]));
  }

  // lightweight-charts 4는 프리미티브 목록만 바꾼다. 별도 축/봉 변경이 없어도 캔버스를 다시 그린다.
  attached(param: SeriesAttachedParameter<Time>) {
    this.attachment = param;
    param.requestUpdate();
  }
  detached() {
    this.attachment?.requestUpdate();
    this.attachment = null;
  }
  paneViews() { return this.views; }

  private draw(target: DrawTarget) {
    if (!this.attachment) return;
    const { chart, series } = this.attachment;
    const { item, asOf } = this.snapshot;
    const scale = chart.timeScale();
    const pixel = ({ date, price }: StructurePoint): XY | null => {
      if (date > asOf) return null;
      const x = scale.timeToCoordinate(date);
      const y = series.priceToCoordinate(price);
      return x === null || y === null ? null : { x, y };
    };
    const style = structureStyle(item);
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, mediaSize.width, mediaSize.height * this.volumeTop);
      ctx.clip();
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.globalAlpha = style.alpha;
      if (this.showNeckline) {
        const start = pixel({ ...item.neckline, date: item.neckline.date < this.firstBar ? this.firstBar : item.neckline.date });
        const end = pixel({ ...item.neckline, date: asOf });
        if (start && end) {
          ctx.strokeStyle = THEME.structureNeckline;
          ctx.lineWidth = 1.3;
          ctx.setLineDash([7, 3, 1, 3]);
          ctx.beginPath();
          ctx.moveTo(start.x, start.y);
          ctx.lineTo(end.x, end.y);
          ctx.stroke();
        }
      }
      ctx.strokeStyle = THEME.structureCurve;
      ctx.lineWidth = style.width;
      ctx.setLineDash(style.dash);
      for (const curve of item.annotation_curves ?? []) {
        if (curve.pivot_date > asOf) continue;
        // 기간 필터 바깥 봉에는 차트 좌표가 없다. 각 시험의 원래 경계 안에서만 그린다.
        const wicks: Wick[] = [];
        for (const sample of curve.samples) {
          const p = pixel(sample);
          if (!p) continue;
          const price = this.bodyEdges.get(sample.date);
          const bodyY = price === undefined ? null : series.priceToCoordinate(price);
          wicks.push({ ...p, bodyY });
        }
        strokeCurve(ctx, wicks, item.direction === "long");
      }
      ctx.setLineDash([]);
      // 확인 봉의 실제 종가는 고리, 재시험 봉에서 엔진이 비교한 넥라인 가격은 마름모다.
      const confirmed = item.confirmed && pixel(item.confirmed);
      ctx.strokeStyle = THEME.structureNeckline;
      ctx.fillStyle = THEME.background;
      ctx.lineWidth = 1.3;
      if (confirmed) {
        ctx.beginPath();
        ctx.arc(confirmed.x, confirmed.y, 3.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
      const retest = item.retest && pixel(item.retest);
      if (retest) {
        ctx.beginPath();
        ctx.moveTo(retest.x, retest.y - 5);
        ctx.lineTo(retest.x + 5, retest.y);
        ctx.lineTo(retest.x, retest.y + 5);
        ctx.lineTo(retest.x - 5, retest.y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
      ctx.restore();
    });
  }
}
