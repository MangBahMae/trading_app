import type { BreakoutResponse } from "../api/breakoutRetest";
import type { ChartStructureResponse } from "../api/chartStructure";
import type { DoubleTopResponse } from "../api/doubleTop";
import type { RiseResponse } from "../api/riseResponse";

export interface StructureSourcePanels {
  rise: RiseResponse | null;
  breakout: BreakoutResponse | null;
  bottom?: ChartStructureResponse | null;
  top?: DoubleTopResponse | null;
}

// 선택일에 열린 패널만 사용한다. 같은 후보는 돌파·재시험 → 상승 대응 → 더블 순서로 표시된다.
export function visibleStructureSources(date: string, { rise, breakout, bottom, top }: StructureSourcePanels) {
  const sources = new Map<string, string>();
  if (rise?.enabled && rise.date === date) {
    for (const event of [...rise.events, ...(rise.details.lifecycle ?? [])]) sources.set(event.id, "상승 대응");
  }
  if (breakout?.enabled && breakout.date === date) {
    for (const event of [...breakout.events, ...breakout.active]) sources.set(event.id, "돌파·재시험");
  }
  function addDouble(event: { id: string; linked_event_id: string | null }, panel: string) {
    const linked = event.linked_event_id;
    if (linked && !sources.has(linked)) sources.set(linked, panel);
    if (!sources.has(event.id)) sources.set(event.id, (linked && sources.get(linked)) || panel);
  }
  if (bottom?.enabled && bottom.date === date && bottom.signal && bottom.signal.publication !== "pending") {
    addDouble(bottom.signal, "더블바텀");
  }
  if (top?.enabled && top.date === date && top.signal && top.signal.publication !== "pending") {
    addDouble(top.signal, "더블탑");
    if (top.signal.long_exit?.occurred_on === date) addDouble(top.signal.long_exit, "더블탑");
  }
  return sources;
}
