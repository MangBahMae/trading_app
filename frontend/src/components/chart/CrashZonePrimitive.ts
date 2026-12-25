import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { CrashLow } from "../../types";
import { zoneHorizontalSpan } from "./chartLogic";
import { THEME } from "./chartTheme";
import type { TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

// 고른 날짜의 급락 저점 재방문이 가리키는 저점 구간(꼬리 끝~몸통 아래) - 급락 저점 캔들부터 고른 날짜까지 흐린 회색 띠.
// 보기용이라 테두리와 글자가 없고 누를 수도 없다. 캔들과 존 아래에 깔리고, 좌표는 그릴 때마다 차트에서 구한다.
export class CrashZonePrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private crash: CrashLow | null = null;
  private date: string | null = null;
  private axis: TimeAxis | null = null;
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

  // crash: date 하루의 신호가 가리키는 급락 저점(그 신호가 없으면 null)
  setData(date: string | null, crash: CrashLow | null, axis: TimeAxis): void {
    this.date = date;
    this.crash = crash;
    this.axis = axis;
    this.attachment?.requestUpdate();
  }

  private draw(target: DrawTarget): void {
    const { attachment, axis, crash, date } = this;
    if (!attachment || !axis || !crash || date === null) return;
    const span = zoneHorizontalSpan(crash.date, date, axis.firstDate, axis.dateToX);   // 저점이 표시 기간보다 앞이면 왼쪽 끝부터
    const top = attachment.series.priceToCoordinate(crash.top);
    const bottom = attachment.series.priceToCoordinate(crash.low);
    if (!span || top === null || bottom === null) return;
    target.useMediaCoordinateSpace(({ context }) => {
      context.fillStyle = THEME.crashZone;
      context.fillRect(span[0], top, span[1] - span[0], bottom - top);
    });
  }
}
