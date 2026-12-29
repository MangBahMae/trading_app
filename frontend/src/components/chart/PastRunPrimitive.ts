import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { LongRun } from "../../types";
import type { Bar } from "./chartLogic";
import { THEME } from "./chartTheme";
import { PAST_RUN_WIDTHS_PX, runWidth } from "./longRun";
import type { TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

const CROSS_HALF_PX = 5;   // 손절 ✕ 크기의 절반
const CROSS_WIDTH = 2;

// 끝난 롱 진행 기록 - 거래량 바로 위의 얇은 띠. 판 횟수마다 가늘어지고 손절이면 끝에 ✕. 가격과 무관하고 누를 수 없다.
export class PastRunPrimitive implements ISeriesPrimitive<Time> {
  private requestUpdate: (() => void) | null = null;
  private runs: readonly LongRun[] = [];
  private bars: readonly Bar[] = [];
  private axis: TimeAxis | null = null;
  private center = 0;
  private readonly views: ISeriesPrimitivePaneView[] = [{
    zOrder: () => "normal",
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

  // center: 띠 가운데의 높이(차트 높이에 대한 비율, chartView.paneLayout의 band)
  setData(runs: readonly LongRun[], bars: readonly Bar[], axis: TimeAxis, center: number): void {
    this.runs = runs;
    this.bars = bars;
    this.axis = axis;
    this.center = center;
    this.requestUpdate?.();
  }

  private draw(target: DrawTarget): void {
    const { axis } = this;
    if (!axis || this.runs.length === 0) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const y = mediaSize.height * this.center;
      for (const run of this.runs) {
        const path = this.bars.filter((bar) => bar.time >= run.start && bar.time <= run.end)
          .map(({ time }) => ({ time, x: axis.dateToX(time) }));
        const first = path[0]?.x, last = path[path.length - 1]?.x;
        if (first == null || last == null || last < 0 || first > mediaSize.width) continue;

        ctx.fillStyle = THEME.longRun.line;
        for (let from = 0; from < path.length - 1;) {   // 굵기가 같은 구간끼리 한 번에 칠한다
          const width = runWidth(run, path[from].time, PAST_RUN_WIDTHS_PX);
          const start = path[from].x!;
          do from += 1; while (from < path.length - 1 && runWidth(run, path[from].time, PAST_RUN_WIDTHS_PX) === width);
          ctx.fillRect(start, y - width / 2, path[from].x! - start, width);
        }

        if (run.status === "stopped") {
          ctx.setLineDash([]);
          ctx.strokeStyle = THEME.longRun.stop;
          ctx.lineWidth = CROSS_WIDTH;
          ctx.beginPath();
          for (const slope of [1, -1]) {
            ctx.moveTo(last - CROSS_HALF_PX, y - CROSS_HALF_PX * slope);
            ctx.lineTo(last + CROSS_HALF_PX, y + CROSS_HALF_PX * slope);
          }
          ctx.stroke();
        }
      }
    });
  }
}
