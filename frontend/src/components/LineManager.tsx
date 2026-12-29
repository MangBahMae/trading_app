import { useId, useState } from "react";
import { useDismiss } from "../hooks/useDismiss";
import type { ManualLine } from "../types";
import { TOOL_ICON_PROPS } from "./ToolRail";
import rail from "./ToolRail.module.css";
import styles from "./LineManager.module.css";

interface Props {
  lines: ManualLine[];
  onDelete: (lineId: number) => void;
  // true면 목록만 보여주고 삭제 버튼은 없다(1W: 일봉에서 그린 선/존은 1D에서만 편집)
  readOnly?: boolean;
}

// 도구 막대 맨 아래의 "그은 선 관리" - 누르면 옆에 목록(+ 삭제 버튼)이 열린다. 지워도 열려 있고, 바깥을 누르거나 Esc면 닫힌다.
export default function LineManager({ lines, onDelete, readOnly = false }: Props) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const ref = useDismiss<HTMLDivElement>(open, () => setOpen(false));
  return (
    <div className={styles.wrap} ref={ref}>
      <button type="button" className={open ? rail.toolActive : rail.tool} aria-label="그은 선 관리" data-tip="그은 선 관리"
        aria-expanded={open} aria-controls={open ? listId : undefined} onClick={() => setOpen(!open)}>
        <svg {...TOOL_ICON_PROPS}>
          <path d="M10 3l7 3.7-7 3.7-7-3.7z" /><path d="M3 10l7 3.7 7-3.7" /><path d="M3 13.3L10 17l7-3.7" />
        </svg>
      </button>
      {open && (
        <div id={listId} role="group" aria-label="그은 선 목록" className={styles.popover}>
          <div className={styles.title}>{readOnly ? `그은 선 (${lines.length}개) · 편집은 1D에서` : `그은 선 관리 (${lines.length}개)`}</div>
          {lines.length === 0 ? <p className={styles.empty}>아직 그은 선이 없습니다.</p> : (
            <ul className={styles.list}>
              {lines.map((line) => (
                <li key={line.id} className={styles.row}>
                  <span>{line.label}</span>
                  {!readOnly && <button type="button" onClick={() => onDelete(line.id)}>삭제</button>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
