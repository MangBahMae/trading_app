import type { ReactNode } from "react";
import type { DrawMode } from "../types";
import styles from "./ToolRail.module.css";

export const TOOL_ICON_PROPS = {
  width: 20, height: 20, viewBox: "0 0 20 20", fill: "none", stroke: "currentColor", strokeWidth: 1.5,
  strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true,
} as const;

const ICONS: Record<DrawMode, ReactNode> = {
  select: <svg {...TOOL_ICON_PROPS}><path d="M5 3.5l10 6.2-4.4 1.2-1.4 4.4z" fill="currentColor" /></svg>,
  trend: <svg {...TOOL_ICON_PROPS}><line x1="4" y1="16" x2="16" y2="4" /></svg>,
  horizontal: <svg {...TOOL_ICON_PROPS}><line x1="3" y1="10" x2="17" y2="10" /></svg>,
  zone: <svg {...TOOL_ICON_PROPS}><rect x="3" y="5.5" width="14" height="9" /></svg>,
};

// label은 접근성 이름, tip은 hover 툴팁 문구.
export const DRAW_TOOLS: { value: DrawMode; label: string; tip: string }[] = [
  { value: "select", label: "캔들 선택", tip: "캔들 선택" },
  { value: "trend", label: "추세선 그리기 (클릭 2번)", tip: "추세선 · 클릭 2번" },
  { value: "horizontal", label: "수평선 그리기 (클릭 1번)", tip: "수평선 · 클릭 1번" },
  { value: "zone", label: "존 그리기 (클릭 2번)", tip: "존 · 클릭 2번" },
];

interface Props {
  mode: DrawMode;
  onChange: (mode: DrawMode) => void;
  // false면 그리기 도구(선택 제외)를 비활성화한다 - 1W에서는 일봉 선/존을 표시만 하고 그리지 못한다.
  drawingEnabled?: boolean;
  children?: ReactNode;   // 맨 아래 칸 (그은 선 관리)
}

// 왼쪽 세로 도구 막대 - 캔들 선택 / 추세선, 수평선, 존 / 그은 선 관리. 그리기 모드는 하나만 활성.
export default function ToolRail({ mode, onChange, drawingEnabled = true, children }: Props) {
  return (
    <div className={styles.rail}>
      <div className={styles.group} role="radiogroup" aria-label="그리기 도구">
        {DRAW_TOOLS.map((tool) => {
          const disabled = !drawingEnabled && tool.value !== "select";
          return (
            <button
              key={tool.value}
              type="button"
              role="radio"
              aria-checked={mode === tool.value}
              aria-label={tool.label}
              data-tip={disabled ? `${tool.tip.split(" · ")[0]} · 1D에서만 그릴 수 있음` : tool.tip}
              disabled={disabled}
              className={mode === tool.value ? styles.toolActive : styles.tool}
              onClick={() => onChange(tool.value)}
            >
              {ICONS[tool.value]}
            </button>
          );
        })}
      </div>
      {children && <div className={styles.group}>{children}</div>}
    </div>
  );
}
