import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { DoublePatternLine } from "../../types";
import { THEME } from "./chartTheme";
import type { TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

const LINE_WIDTH = 2.5;
const SMALL_LINE_WIDTH = 1.25;
const SMALL_OPACITY = 0.45;
const NECKLINE_WIDTH = 1;
const OUTLINE_PX = 0.75;         // 캔들 위에서도 보이게 선 바깥에 두르는 배경색 테두리
const DOT_RADIUS = 4;
const FORMING_DASH = [6, 4];
const NECKLINE_DASH = [3, 3];

// 더블바텀의 W, 더블탑의 M 선과 점선 완성선. 신호가 아니라 보기용이다.
// 좌표는 그릴 때마다 차트에서 구하므로 줌/스크롤을 따라간다. setData([])면 아무것도 안 그린다(패턴 꺼짐, 주봉).
export class DoublePatternPrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private lines: readonly DoublePatternLine[] = [];
  private axis: TimeAxis | null = null;
  private readonly views: ISeriesPrimitivePaneView[] = [{
    zOrder: () => "normal",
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

  setData(lines: readonly DoublePatternLine[], axis: TimeAxis): void {
    // 작은 것을 먼저 그려서 큰 패턴이 위에 오게 한다
    this.lines = [...lines].sort((a, b) => Number(b.small) - Number(a.small) || a.height - b.height);
    this.axis = axis;
    this.attachment?.requestUpdate();
  }

  private draw(target: DrawTarget): void {
    const { attachment, axis } = this;
    if (!attachment || !axis || this.lines.length === 0) return;
    const { series } = attachment;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save();
      ctx.lineJoin = "round";
      ctx.lineCap = "round";

      for (const line of this.lines) {
        const points: { x: number; y: number }[] = [];
        for (const { date, price } of line.points) {
          const x = axis.dateToX(date);
          const y = series.priceToCoordinate(price);
          if (x !== null && y !== null) points.push({ x, y });
        }
        const necklineY = series.priceToCoordinate(line.neckline);
        if (points.length < line.points.length || necklineY === null) continue;
        const [start, first, middle, second, end] = points;
        if (end.x < 0 || start.x > mediaSize.width) continue;

        const color = THEME.doublePattern[line.side];
        const width = line.small ? SMALL_LINE_WIDTH : LINE_WIDTH;
        ctx.globalAlpha = line.small ? SMALL_OPACITY : 1;

        ctx.strokeStyle = color;
        ctx.lineWidth = NECKLINE_WIDTH;
        ctx.setLineDash(NECKLINE_DASH);
        ctx.beginPath();
        ctx.moveTo(start.x, necklineY);
        ctx.lineTo(end.x, necklineY);
        ctx.stroke();

        ctx.setLineDash(line.status === "forming" ? FORMING_DASH : []);
        ctx.beginPath();
        ctx.moveTo(start.x, start.y);
        for (const { x, y } of [first, middle, second, end]) ctx.lineTo(x, y);
        if (!line.small) {
          ctx.strokeStyle = THEME.background;
          ctx.lineWidth = width + OUTLINE_PX * 2;
          ctx.stroke();
        }
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        ctx.stroke();

        ctx.setLineDash([]);
        ctx.fillStyle = color;
        for (const { x, y } of [first, second]) {
          ctx.beginPath();
          ctx.arc(x, y, line.small ? DOT_RADIUS / 2 : DOT_RADIUS, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      ctx.restore();
    });
  }
}
