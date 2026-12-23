import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { DoublePatternFill } from "../../types";
import type { Bar } from "./chartLogic";
import { THEME } from "./chartTheme";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

// 완성선과 캔들 사이의 경계: 더블바텀은 고가, 더블탑은 저가. 완성선을 넘은 곳은 완성선에 붙여 칠할 폭이 0이 되게 한다.
export function fillEdge(fill: DoublePatternFill, bars: readonly Bar[]): { date: string; price: number }[] {
  return bars.filter((bar) => bar.time >= fill.start && bar.time <= fill.end).map((bar) => ({
    date: bar.time,
    price: fill.side === "long" ? Math.min(bar.high, fill.neckline) : Math.max(bar.low, fill.neckline),
  }));
}

// 완성된 더블바텀/더블탑의 연한 색칠과 점선 완성선. 신호가 아니라 보기용이며 캔들 아래에 깔린다.
// 좌표는 그릴 때마다 차트에서 구하므로 줌/스크롤을 따라간다. setData([])면 아무것도 안 그린다(토글 OFF, 주봉).
export class DoublePatternPrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private shapes: { side: DoublePatternFill["side"]; neckline: number; edge: ReturnType<typeof fillEdge> }[] = [];
  private readonly views: ISeriesPrimitivePaneView[] = [{
    zOrder: () => "bottom",
    renderer: () => ({ draw: (target: DrawTarget) => this.draw(target) }),
  }];

  attached(param: SeriesAttachedParameter<Time>): void {
    this.attachment = param;
  }

  detached(): void {
    this.attachment = null;
  }

  paneViews(): readonly ISeriesPrimitivePaneView[] {
    return this.views;
  }

  setData(fills: readonly DoublePatternFill[], bars: readonly Bar[]): void {
    this.shapes = fills.map((fill) => ({ side: fill.side, neckline: fill.neckline, edge: fillEdge(fill, bars) }));
    this.attachment?.requestUpdate();
  }

  private draw(target: DrawTarget): void {
    if (!this.attachment || this.shapes.length === 0) return;
    const { chart, series } = this.attachment;
    const scale = chart.timeScale();
    target.useMediaCoordinateSpace(({ context: ctx }) => {
      ctx.save();
      for (const { side, neckline, edge } of this.shapes) {
        const lineY = series.priceToCoordinate(neckline);
        if (lineY === null) continue;
        const points: { x: number; y: number }[] = [];
        for (const { date, price } of edge) {
          const x = scale.timeToCoordinate(date);
          const y = series.priceToCoordinate(price);
          if (x !== null && y !== null) points.push({ x, y });
        }
        if (points.length < 2) continue;   // 기간 필터 밖
        const left = points[0].x, right = points[points.length - 1].x;
        const color = THEME.doublePattern[side];

        ctx.fillStyle = color.fill;
        ctx.beginPath();
        ctx.moveTo(left, lineY);
        for (const { x, y } of points) ctx.lineTo(x, y);
        ctx.lineTo(right, lineY);
        ctx.closePath();
        ctx.fill();

        ctx.strokeStyle = color.line;
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(left, lineY);
        ctx.lineTo(right, lineY);
        ctx.stroke();
      }
      ctx.restore();
    });
  }
}
