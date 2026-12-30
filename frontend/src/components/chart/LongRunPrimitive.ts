import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import type { Bar } from "./chartLogic";
import { CHART_FONT, THEME } from "./chartTheme";
import { MIN_NUMBER_SPACING_PX, openLabelBox, PAST_RUN_ALPHA, raiseAbove, runWidth, type ChartLongRun, type TextBox } from "./longRun";
import type { TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];

const DOT_RADIUS = 4;
const CROSS_HALF_PX = 5;   // 손절 ✕ 크기의 절반
const CROSS_WIDTH = 2;
const NUMBER_FONT = `600 11px ${CHART_FONT}`;
const NUMBER_HEIGHT_PX = 12;
const NUMBER_GAP_PX = 3;   // 캔들 고가와 숫자 사이
const LABEL_FONT = `12px ${CHART_FONT}`;
const LABEL_PADDING_PX = 6;
const LABEL_HEIGHT_PX = 20;

interface PlacedBar { time: string; x: number; mid: number; high: number; low: number }   // 화면 좌표

// 롱 진행선 - 시작한 날부터 끝난 날까지 캔들 몸통의 가운데를 이은 분홍 선. 신호가 아니라 보기용이고 누를 수 없다.
// 끝난 것은 연하게, 진행 중인 것은 진하게 그린다. 좌표는 그릴 때마다 차트에서 구하므로 줌/스크롤을 따라간다.
// setData([])면 아무것도 안 그린다(롱 진행선 꺼짐, 주봉).
export class LongRunPrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private runs: readonly ChartLongRun[] = [];
  private bars: readonly Bar[] = [];
  private axis: TimeAxis | null = null;
  private labelBottom = 1;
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

  // bars: 표시 중인 캔들. 그보다 앞에서 시작한 진행선은 보이는 부분만 그린다.
  // labelBottom: 글자를 놓을 수 있는 아래 끝(차트 높이에 대한 비율)
  setData(runs: readonly ChartLongRun[], bars: readonly Bar[], axis: TimeAxis, labelBottom = 1): void {
    this.labelBottom = labelBottom;
    this.runs = runs;
    this.bars = bars;
    this.axis = axis;
    this.attachment?.requestUpdate();
  }

  private placeBars(): PlacedBar[] {
    const { attachment, axis } = this;
    if (!attachment || !axis) return [];
    const placed: PlacedBar[] = [];
    for (const { time, open, close, high, low } of this.bars) {
      const x = axis.dateToX(time);
      const mid = attachment.series.priceToCoordinate((open + close) / 2);
      const top = attachment.series.priceToCoordinate(high);
      const bottom = attachment.series.priceToCoordinate(low);
      if (x !== null && mid !== null && top !== null && bottom !== null) placed.push({ time, x, mid, high: top, low: bottom });
    }
    return placed;
  }

  private draw(target: DrawTarget): void {
    if (this.runs.length === 0) return;
    const bars = this.placeBars();
    if (bars.length === 0) return;
    const showNumbers = bars.length < 2 || bars[1].x - bars[0].x >= MIN_NUMBER_SPACING_PX;

    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save();
      ctx.lineJoin = "round";
      const numbers: TextBox[] = [];
      for (const run of this.runs) {
        const path = bars.filter((bar) => bar.time >= run.start && bar.time <= run.end);
        if (path.length === 0 || path[path.length - 1].x < 0 || path[0].x > mediaSize.width) continue;
        const last = path[path.length - 1];
        ctx.globalAlpha = run.status === "open" ? 1 : PAST_RUN_ALPHA;

        // 굵기가 같은 구간끼리 이어 긋는다
        ctx.strokeStyle = THEME.longRun.line;
        for (let from = 0; from < path.length - 1;) {
          const width = runWidth(run, path[from].time);
          ctx.lineWidth = width;
          ctx.beginPath();
          ctx.moveTo(path[from].x, path[from].mid);
          do {
            from += 1;
            ctx.lineTo(path[from].x, path[from].mid);
          } while (from < path.length - 1 && runWidth(run, path[from].time) === width);
          ctx.stroke();
        }

        ctx.fillStyle = THEME.longRun.line;
        if (path[0].time === run.start) {
          ctx.beginPath();
          ctx.arc(path[0].x, path[0].mid, DOT_RADIUS, 0, Math.PI * 2);
          ctx.fill();
        }

        if (showNumbers) {
          ctx.font = NUMBER_FONT;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          run.sells.forEach((day, i) => {
            const bar = path.find((candidate) => candidate.time === day);
            if (!bar) return;
            const text = String(i + 1);
            const width = ctx.measureText(text).width;
            const box = raiseAbove(
              { x: bar.x - width / 2, y: bar.high - NUMBER_GAP_PX - NUMBER_HEIGHT_PX, width, height: NUMBER_HEIGHT_PX }, numbers,
            );
            numbers.push(box);
            ctx.fillText(text, bar.x, box.y + NUMBER_HEIGHT_PX / 2);
          });
        }

        if (run.status === "stopped") {
          ctx.strokeStyle = THEME.longRun.stop;
          ctx.lineWidth = CROSS_WIDTH;
          ctx.beginPath();
          for (const slope of [1, -1]) {
            ctx.moveTo(last.x - CROSS_HALF_PX, last.mid - CROSS_HALF_PX * slope);
            ctx.lineTo(last.x + CROSS_HALF_PX, last.mid + CROSS_HALF_PX * slope);
          }
          ctx.stroke();
        }

        if (run.label && last.x <= mediaSize.width) {
          ctx.font = LABEL_FONT;
          const size = { width: Math.ceil(ctx.measureText(run.label).width) + LABEL_PADDING_PX * 2, height: LABEL_HEIGHT_PX };
          const obstacles = [...bars, ...numbers.map((n) => ({ x: n.x + n.width / 2, high: n.y, low: n.y + n.height }))];
          const box = openLabelBox({ x: last.x, y: last.mid }, size, obstacles,
            { width: mediaSize.width, height: mediaSize.height * this.labelBottom });
          ctx.strokeStyle = THEME.longRun.line;
          ctx.lineWidth = 1;
          if (box.x < last.x) {   // 안쪽으로 옮겨 떨어졌으면 마지막 캔들과 세로선으로 잇는다
            ctx.beginPath();
            ctx.moveTo(last.x, last.mid);
            ctx.lineTo(last.x, box.y > last.mid ? box.y : box.y + box.height);
            ctx.stroke();
          }
          ctx.fillStyle = THEME.longRun.labelFill;
          ctx.fillRect(box.x, box.y, box.width, box.height);
          ctx.strokeRect(box.x + 0.5, box.y + 0.5, box.width - 1, box.height - 1);
          ctx.fillStyle = THEME.longRun.labelText;
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          ctx.fillText(run.label, box.x + LABEL_PADDING_PX, box.y + box.height / 2);
        }
      }
      ctx.restore();
    });
  }
}
