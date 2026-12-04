import type {
  ISeriesPrimitive, ISeriesPrimitivePaneRenderer, ISeriesPrimitivePaneView, SeriesAttachedParameter, Time,
} from "lightweight-charts";
import { THEME } from "./chartTheme";
import type { StructureOverlay, StructurePoint, StructureSnapshot } from "./structureOverlay";

type DrawTarget = Parameters<ISeriesPrimitivePaneRenderer["draw"]>[0];
type XY = { x: number; y: number };

export function structureStyle(item: StructureOverlay) {
  if (!item.active) return { width: 1, dash: [2, 5], alpha: 0.4 };
  switch (item.stage) {
    case "candidate": return { width: 3, dash: [], alpha: 1 };
    case "structure": return { width: 2, dash: [], alpha: 0.95 };
    default: return { width: 1.5, dash: [4, 4], alpha: 0.75 };
  }
}

// 시리즈에 붙는 읽기 전용 캔버스 레이어. 수동 도형의 선택/저장·가격축 자동 범위와 독립적이다.
export class StructurePrimitive implements ISeriesPrimitive<Time> {
  private attachment: SeriesAttachedParameter<Time> | null = null;
  private readonly snapshot: StructureSnapshot;
  private readonly showNeckline: boolean;
  private readonly firstBar: string;
  private readonly views: ISeriesPrimitivePaneView[] = [{
    zOrder: () => "normal",
    renderer: () => ({ draw: (target: DrawTarget) => this.draw(target) }),
  }];

  constructor(snapshot: StructureSnapshot, showNeckline: boolean, firstBar: string) {
    this.snapshot = snapshot;
    this.showNeckline = showNeckline;
    this.firstBar = firstBar;
  }

  // lightweight-charts 4는 프리미티브 목록만 바꾼다. 별도 축/봉 변경이 없어도 캔버스를 다시 그린다.
  attached(param: SeriesAttachedParameter<Time>) {
    this.attachment = param;
    param.requestUpdate();
  }
  detached() {
    this.attachment?.requestUpdate();
    this.attachment = null;
  }
  paneViews() { return this.views; }

  private draw(target: DrawTarget) {
    if (!this.attachment) return;
    const { chart, series } = this.attachment;
    const { item, asOf } = this.snapshot;
    const scale = chart.timeScale();
    const pixel = ({ date, price }: StructurePoint): XY | null => {
      if (date > asOf) return null;
      const x = scale.timeToCoordinate(date);
      const y = series.priceToCoordinate(price);
      return x === null || y === null ? null : { x, y };
    };
    const body = item.body.map(pixel);
    const style = structureStyle(item);
    target.useMediaCoordinateSpace(({ context: ctx }) => {
      ctx.save();
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.globalAlpha = style.alpha;
      if (this.showNeckline) {
        const start = pixel({ ...item.neckline, date: item.neckline.date < this.firstBar ? this.firstBar : item.neckline.date });
        const end = pixel({ ...item.neckline, date: asOf });
        if (start && end) {
          ctx.strokeStyle = THEME.structureNeckline;
          ctx.lineWidth = 1.3;
          ctx.setLineDash([7, 3, 1, 3]);
          ctx.beginPath();
          ctx.moveTo(start.x, start.y);
          ctx.lineTo(end.x, end.y);
          ctx.stroke();
        }
      }
      const color = item.direction === "long" ? THEME.structureLong : THEME.structureShort;
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = style.width;
      ctx.setLineDash(style.dash);
      ctx.beginPath();
      let connected = false;
      for (const position of body) {
        if (position) {
          if (connected) ctx.lineTo(position.x, position.y);
          else ctx.moveTo(position.x, position.y);
        }
        connected = position !== null;
      }
      ctx.stroke();
      ctx.setLineDash([]);
      // W/M·트리플은 원본 피벗을 작은 점으로 구분한다. 둥근 구조의 일봉 종가는 연속 선분으로 보인다.
      if (!item.pattern.startsWith("rounded_")) {
        for (const position of body) {
          if (!position) continue;
          ctx.beginPath();
          ctx.arc(position.x, position.y, style.width, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      // 확인 봉의 실제 종가는 고리, 재시험 봉에서 엔진이 비교한 넥라인 가격은 마름모다.
      const confirmed = item.confirmed && pixel(item.confirmed);
      ctx.fillStyle = THEME.background;
      ctx.lineWidth = 1.7;
      if (confirmed) {
        ctx.beginPath();
        ctx.arc(confirmed.x, confirmed.y, 3.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
      const retest = item.retest && pixel(item.retest);
      if (retest) {
        ctx.beginPath();
        ctx.moveTo(retest.x, retest.y - 5);
        ctx.lineTo(retest.x + 5, retest.y);
        ctx.lineTo(retest.x, retest.y + 5);
        ctx.lineTo(retest.x - 5, retest.y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
      ctx.restore();
    });
  }
}
