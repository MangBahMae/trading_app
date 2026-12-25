import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { RetestZone } from "../../types";
import { zoneHorizontalSpan } from "./chartLogic";
import { THEME } from "./chartTheme";
import type { TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

// 고른 날짜의 재방문 신호가 가리키는 구간(급락 저점의 꼬리 끝~몸통 아래, 직전 고점의 몸통 위~꼬리 끝) - 그 캔들부터
// 고른 날짜까지 흐린 회색 띠. 보기용이라 테두리와 글자가 없고 누를 수도 없다. 캔들과 존 아래에 깔리고, 좌표는 그릴 때마다 차트에서 구한다.
export class RetestZonePrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private zones: readonly RetestZone[] = [];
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

  // zones: date 하루의 재방문 신호가 가리키는 구간
  setData(date: string | null, zones: readonly RetestZone[], axis: TimeAxis): void {
    this.date = date;
    this.zones = zones;
    this.axis = axis;
    this.attachment?.requestUpdate();
  }

  private draw(target: DrawTarget): void {
    const { attachment, axis, date } = this;
    if (!attachment || !axis || date === null || this.zones.length === 0) return;
    target.useMediaCoordinateSpace(({ context }) => {
      context.fillStyle = THEME.retestZone;
      for (const zone of this.zones) {
        const span = zoneHorizontalSpan(zone.date, date, axis.firstDate, axis.dateToX);   // 그 캔들이 표시 기간보다 앞이면 왼쪽 끝부터
        const top = attachment.series.priceToCoordinate(zone.top);
        const bottom = attachment.series.priceToCoordinate(zone.low);
        if (!span || top === null || bottom === null) continue;
        context.fillRect(span[0], top, span[1] - span[0], bottom - top);
      }
    });
  }
}
