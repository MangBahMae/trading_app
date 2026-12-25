import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { InvalidationLine } from "../../types";
import { THEME } from "./chartTheme";
import { addDays, type TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

const LINE_WIDTH = 1.5;
const LINE_DASH = [4, 3];
const CROSS_WIDTH = 2;
const CROSS_HALF_PX = 5;   // ✕ 크기의 절반
const MIN_BARS = 5;        // 안 깨진 선의 최소 길이(칸) - 크로스 예고선과 같다

// 고른 날짜의 무효선 - 신호 캔들부터 무효된 날(없으면 마지막으로 본 날)까지 노란 점선, 무효된 날에는 ✕.
// 최근 신호라 뒤에 캔들이 모자라면 안 깨진 선만 오른쪽 빈 공간까지 늘려 최소 MIN_BARS칸으로 보인다.
// 보기용이라 글자가 없고 누를 수도 없다. 좌표는 그릴 때마다 차트에서 구하므로 줌/스크롤을 따라간다.
export class InvalidationPrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private lines: readonly InvalidationLine[] = [];
  private date: string | null = null;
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

  // lines: date 하루의 신호에 붙은 무효선
  setData(date: string | null, lines: readonly InvalidationLine[], axis: TimeAxis): void {
    this.date = date;
    this.lines = lines;
    this.axis = axis;
    this.attachment?.requestUpdate();
  }

  private draw(target: DrawTarget): void {
    const { attachment, axis, date } = this;
    if (!attachment || !axis || date === null || this.lines.length === 0) return;
    const start = axis.dateToX(date);
    if (start === null) return;
    const minEndDate = addDays(date, MIN_BARS * axis.stepDays);
    const minEnd = minEndDate === null ? null : axis.dateToX(minEndDate);

    target.useMediaCoordinateSpace(({ context: ctx }) => {
      ctx.save();
      ctx.strokeStyle = THEME.invalidation;
      for (const line of this.lines) {
        const lineEnd = axis.dateToX(line.end);
        const y = attachment.series.priceToCoordinate(line.price);
        if (lineEnd === null || y === null) continue;
        const end = line.broken || minEnd === null ? lineEnd : Math.max(lineEnd, minEnd);
        ctx.lineWidth = LINE_WIDTH;
        ctx.setLineDash(LINE_DASH);
        ctx.beginPath();
        ctx.moveTo(start, y);
        ctx.lineTo(end, y);
        ctx.stroke();
        if (!line.broken) continue;
        ctx.lineWidth = CROSS_WIDTH;
        ctx.setLineDash([]);
        ctx.beginPath();
        for (const slope of [1, -1]) {
          ctx.moveTo(end - CROSS_HALF_PX, y - CROSS_HALF_PX * slope);
          ctx.lineTo(end + CROSS_HALF_PX, y + CROSS_HALF_PX * slope);
        }
        ctx.stroke();
      }
      ctx.restore();
    });
  }
}
