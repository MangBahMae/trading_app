import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import { halfBarWidth } from "./chartLogic";
import { THEME } from "./chartTheme";
import type { TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

const MIN_WIDTH_PX = 3;   // 축소해서 캔들이 가늘어져도 띠가 보이게

// 고른 날짜의 캔들 뒤에 까는 연한 세로 띠. 캔들 한 칸 너비이고 누를 수 없다. 좌표는 그릴 때마다 차트에서 구한다.
export class SelectedDayPrimitive implements ISeriesPrimitive<Time> {
  private requestUpdate: (() => void) | null = null;
  private date: string | null = null;
  private axis: TimeAxis | null = null;
  private readonly views: ISeriesPrimitivePaneView[] = [{
    zOrder: () => "bottom",
    renderer: () => ({ draw: (target: DrawTarget) => this.draw(target) }),
  }];

  attached(param: SeriesAttachedParameter<Time>): void {
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.requestUpdate = null;
  }

  paneViews(): readonly ISeriesPrimitivePaneView[] {
    return this.views;
  }

  setData(date: string | null, axis: TimeAxis): void {
    this.date = date;
    this.axis = axis;
    this.requestUpdate?.();
  }

  private draw(target: DrawTarget): void {
    const { axis, date } = this;
    const x = axis && date !== null ? axis.dateToX(date) : null;
    if (!axis || date === null || x === null) return;
    const width = Math.max(MIN_WIDTH_PX, halfBarWidth(date, axis.stepDays, axis.dateToX) * 2);
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.fillStyle = THEME.selectedDay;
      context.fillRect(x - width / 2, 0, width, mediaSize.height);
    });
  }
}
