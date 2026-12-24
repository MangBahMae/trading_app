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
const LABEL_FONT = "600 12px sans-serif";
const LABEL_OUTLINE_WIDTH = 3;
const LABEL_HEIGHT = 16;
const LABEL_GAP = 6;             // 가운데 고점과 글자 사이
const FORMING_DASH = [6, 4];
const NECKLINE_DASH = [3, 3];

export interface PatternLabel {
  x: number;        // 왼쪽 끝
  y: number;        // 위쪽 끝
  width: number;
  size: number;     // 패턴 높이 - 겹치면 큰 쪽을 남긴다
  color: string;
  text: string;
}

export function labelText({ side, status }: DoublePatternLine): string {
  if (status === "forming") return "만드는 중";
  return side === "long" ? "더블바텀" : "더블탑";
}

// 글자끼리 겹치면 큰 패턴의 글자만 남긴다.
export function keepLargerLabels(labels: readonly PatternLabel[]): PatternLabel[] {
  const kept: PatternLabel[] = [];
  for (const label of [...labels].sort((a, b) => b.size - a.size)) {
    const overlaps = kept.some((k) => label.x < k.x + k.width && k.x < label.x + label.width
      && Math.abs(label.y - k.y) < LABEL_HEIGHT);
    if (!overlaps) kept.push(label);
  }
  return kept;
}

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
      ctx.font = LABEL_FONT;
      const labels: PatternLabel[] = [];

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

        if (line.small || middle.x < 0 || middle.x > mediaSize.width) continue;
        const text = labelText(line);
        const textWidth = ctx.measureText(text).width;
        labels.push({
          text, color, width: textWidth, size: line.height,
          x: Math.min(Math.max(middle.x - textWidth / 2, 2), mediaSize.width - textWidth - 2),
          y: line.side === "long" ? middle.y - LABEL_GAP - LABEL_HEIGHT : middle.y + LABEL_GAP,
        });
      }

      ctx.globalAlpha = 1;
      ctx.textBaseline = "middle";
      ctx.textAlign = "left";
      ctx.strokeStyle = THEME.background;
      ctx.lineWidth = LABEL_OUTLINE_WIDTH;
      for (const { x, y, text, color } of keepLargerLabels(labels)) {
        ctx.strokeText(text, x, y + LABEL_HEIGHT / 2);
        ctx.fillStyle = color;
        ctx.fillText(text, x, y + LABEL_HEIGHT / 2);
      }
      ctx.restore();
    });
  }
}
