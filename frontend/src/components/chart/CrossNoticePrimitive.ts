import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { EmaCross } from "../../types";
import { THEME } from "./chartTheme";
import { addDays, type TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

const LINE_BARS = 5;   // 고른 캔들에서 오른쪽으로 긋는 칸 수
const LINE_WIDTH = 1;
const LINE_DASH = [2, 2];

// 고른 날짜의 골든/데드크로스 예고 - 필요 종가 높이에 짧고 연한 점선. 신호가 아니라 보기용이고 글자는 쓰지 않는다.
// 좌표는 그릴 때마다 차트에서 구하므로 줌/스크롤을 따라간다. 마지막 캔들이면 오른쪽 빈 공간으로 이어진다.
export class CrossNoticePrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private crosses: readonly EmaCross[] = [];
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

  // crosses: date 하루의 표시. 이미 난 크로스는 가격(price)이 없어서 그리지 않는다.
  setData(date: string | null, crosses: readonly EmaCross[], axis: TimeAxis): void {
    this.date = date;
    this.crosses = crosses;
    this.axis = axis;
    this.attachment?.requestUpdate();
  }

  private draw(target: DrawTarget): void {
    const { attachment, axis, date } = this;
    if (!attachment || !axis || date === null || this.crosses.length === 0) return;
    const endDate = addDays(date, LINE_BARS * axis.stepDays);
    const start = axis.dateToX(date);
    const end = endDate === null ? null : axis.dateToX(endDate);
    if (start === null || end === null) return;

    target.useMediaCoordinateSpace(({ context: ctx }) => {
      ctx.save();
      ctx.lineWidth = LINE_WIDTH;
      ctx.setLineDash(LINE_DASH);
      for (const { kind, price } of this.crosses) {
        const y = price === null ? null : attachment.series.priceToCoordinate(price);
        if (y === null) continue;
        ctx.strokeStyle = THEME.emaCross[kind];
        ctx.beginPath();
        ctx.moveTo(start, y);
        ctx.lineTo(end, y);
        ctx.stroke();
      }
      ctx.restore();
    });
  }
}
