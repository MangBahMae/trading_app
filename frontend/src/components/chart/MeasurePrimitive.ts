import type {
  ISeriesApi, ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView,
  SeriesAttachedParameter, SeriesType, Time,
} from "lightweight-charts";
import { CHART_FONT, THEME } from "./chartTheme";
import { measureLabelPosition, measureStats, measureTexts, type MeasureRange } from "./measure";
import type { BarIndex, TimeAxis } from "./timeAxis";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];
type Context = Parameters<Parameters<DrawTarget["useMediaCoordinateSpace"]>[0]>[0]["context"];

const ARROW_HEAD_PX = 5;
const FONT = `12px ${CHART_FONT}`;
const LINE_HEIGHT_PX = 17;
const LABEL_PADDING_PX = 8;

// (x1, y1)에서 (x2, y2)로 가는 가로 또는 세로 화살표
function drawArrow(context: Context, x1: number, y1: number, x2: number, y2: number) {
  const length = Math.abs(x2 - x1) + Math.abs(y2 - y1);
  if (length === 0) return;
  const head = Math.min(ARROW_HEAD_PX, length);
  const dx = Math.sign(x2 - x1) * head, dy = Math.sign(y2 - y1) * head;
  context.beginPath();
  context.moveTo(x1, y1);
  context.lineTo(x2, y2);
  context.moveTo(x2 - dx - dy, y2 - dy - dx);
  context.lineTo(x2, y2);
  context.lineTo(x2 - dx + dy, y2 - dy + dx);
  context.stroke();
}

// Shift + 클릭으로 잰 네모, 화살표, 숫자 상자(measure.ts). 날짜와 가격으로 들고 있다가 그릴 때 좌표로 바꾸므로
// 확대하거나 옮겨도 같은 자리에 붙어 있다. 차트에 한 번 붙여 두고 상태만 바꾼다.
export class MeasurePrimitive implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private readonly view: ISeriesPrimitivePaneView = {
    zOrder: () => "top",
    renderer: () => ({ draw: (target: DrawTarget) => this.draw(target) }),
  };

  private data: { candles: readonly { volume: number }[]; index: BarIndex; axis: TimeAxis } | null = null;
  private range: MeasureRange | null = null;

  attached(param: SeriesAttachedParameter<Time>): void {
    this.series = param.series;
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.series = null;
    this.requestUpdate = null;
  }

  paneViews(): readonly ISeriesPrimitivePaneView[] {
    return [this.view];
  }

  // 표시 중인 캔들이 바뀔 때마다 갱신한다.
  setData(candles: readonly { volume: number }[], index: BarIndex, axis: TimeAxis): void {
    this.data = { candles, index, axis };
    this.requestUpdate?.();
  }

  setRange(range: MeasureRange | null): void {
    this.range = range;
    this.requestUpdate?.();
  }

  private draw(target: DrawTarget): void {
    const { series, data, range } = this;
    if (!series || !data || !range) return;
    const stats = measureStats(range, data.index, data.candles);
    const x1 = data.axis.dateToX(range.start.time), x2 = data.axis.dateToX(range.end.time);
    const y1 = series.priceToCoordinate(range.start.price), y2 = series.priceToCoordinate(range.end.price);
    if (!stats || x1 === null || x2 === null || y1 === null || y2 === null) return;

    const rising = stats.change >= 0;
    const colors = rising ? THEME.measure.up : THEME.measure.down;
    const box = { left: Math.min(x1, x2), right: Math.max(x1, x2), top: Math.min(y1, y2), bottom: Math.max(y1, y2) };

    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.fillStyle = colors.fill;
      context.fillRect(box.left, box.top, box.right - box.left, box.bottom - box.top);

      context.setLineDash([]);
      context.lineWidth = 1;
      context.strokeStyle = colors.strong;
      const midX = (x1 + x2) / 2, midY = (y1 + y2) / 2;
      drawArrow(context, x1, midY, x2, midY);
      drawArrow(context, midX, y1, midX, y2);

      const texts = measureTexts(stats);
      context.font = FONT;
      const label = {
        width: Math.ceil(Math.max(...texts.map((text) => context.measureText(text).width))) + LABEL_PADDING_PX * 2,
        height: texts.length * LINE_HEIGHT_PX + LABEL_PADDING_PX,
      };
      const { x, y } = measureLabelPosition(box, rising, label, mediaSize);
      context.fillStyle = colors.strong;
      context.fillRect(x, y, label.width, label.height);
      context.fillStyle = THEME.measure.text;
      context.textAlign = "center";
      context.textBaseline = "middle";
      texts.forEach((text, i) => {
        context.fillText(text, x + label.width / 2, y + LABEL_PADDING_PX / 2 + LINE_HEIGHT_PX * (i + 0.5));
      });
    });
  }
}
