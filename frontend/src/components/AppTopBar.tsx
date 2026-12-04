import type { ReactNode } from "react";
import styles from "./AppTopBar.module.css";

export type Menu = "scanner" | "candle-validation" | "position-sizing" | "trade-journal";

const MENU_ITEMS: { value: Menu; label: string }[] = [
  { value: "scanner", label: "신호 스캐너" },
  { value: "candle-validation", label: "캔들 검증" },
  { value: "trade-journal", label: "매매 기록" },
  { value: "position-sizing", label: "포지션 사이징" },
];

// 화면 전환 메뉴는 스캐너와 공용 상단 바에서 함께 쓴다.
export function AppNav({ menu, onMenu }: { menu: Menu; onMenu: (menu: Menu) => void }) {
  return (
    <nav className={styles.nav} aria-label="화면 전환">
      {MENU_ITEMS.map((item) => (
        <button
          key={item.value}
          type="button"
          aria-current={menu === item.value ? "page" : undefined}
          className={menu === item.value ? styles.navButtonActive : styles.navButton}
          onClick={() => onMenu(item.value)}
        >
          {item.label}
        </button>
      ))}
    </nav>
  );
}

interface Props {
  left?: ReactNode;     // 화면별 제목/보조 정보 (스캐너: "BTCUSDT · 1D" + 데이터 범위)
  nav: ReactNode;       // <AppNav />
  actions?: ReactNode;  // 화면별 오른쪽 동작 (스캐너: 새로고침 아이콘 버튼)
}

// 얇은 공용 상단 바: 왼쪽 정보 | 오른쪽 메뉴 탭 + 동작.
export default function AppTopBar({ left, nav, actions }: Props) {
  return (
    <header className={styles.bar}>
      <div className={styles.left}>{left}</div>
      <div className={styles.right}>
        {nav}
        {actions}
      </div>
    </header>
  );
}
