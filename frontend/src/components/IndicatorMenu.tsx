import { useId, useState, type ReactNode } from "react";
import { useDismiss } from "../hooks/useDismiss";
import styles from "./IndicatorMenu.module.css";

export interface IndicatorItem {
  key: string;
  label: string;       // 접근성 이름이자 화면 글자 (예: "EMA20")
  color: string;
  active: boolean;
  onToggle: () => void;
}

interface Props {
  groups: IndicatorItem[][];   // 묶음 사이에는 얇은 선을 긋는다. 빈 묶음은 건너뛴다
  children?: ReactNode;        // 맨 아래에 붙는 추가 컨트롤 (횡보 음영의 N/K 입력칸)
}

// 상단 바의 인디케이터 메뉴 - 차트에 그리는 것을 켜고 끈다. 항목을 눌러도 열려 있고, 바깥을 누르거나 Esc면 닫힌다.
export default function IndicatorMenu({ groups, children }: Props) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const ref = useDismiss<HTMLDivElement>(open, () => setOpen(false));
  return (
    <div className={styles.wrap} ref={ref}>
      <button type="button" className={open ? styles.buttonOpen : styles.button} aria-expanded={open}
        aria-controls={open ? menuId : undefined} onClick={() => setOpen(!open)}>
        <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <polyline points="2.5 14.5 7 8.5 11 12 16 5.5" /><circle cx="16.4" cy="5" r="1.2" fill="currentColor" />
        </svg>
        인디케이터
      </button>
      {open && (
        <div id={menuId} role="group" aria-label="인디케이터 목록" className={styles.menu}>
          {groups.filter((items) => items.length > 0).map((items) => (
            <div key={items[0].key} className={styles.items}>
              {items.map((item) => (
                <button key={item.key} type="button" role="checkbox" aria-checked={item.active} aria-label={item.label}
                  className={styles.item} onClick={item.onToggle}>
                  <span className={styles.check} aria-hidden="true">
                    {item.active && <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="2"
                      strokeLinecap="round" strokeLinejoin="round"><polyline points="2 6.5 5 9.5 10 3" /></svg>}
                  </span>
                  <span>{item.label}</span>
                  <span className={styles.swatch} style={{ background: item.color }} aria-hidden="true" />
                </button>
              ))}
            </div>
          ))}
          {children && <div className={styles.extra}>{children}</div>}
        </div>
      )}
    </div>
  );
}
