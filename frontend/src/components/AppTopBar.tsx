import type { ReactNode } from "react";
import styles from "./AppTopBar.module.css";

export type Menu = "scanner" | "position-sizing" | "trade-journal";

const MENU_ITEMS: { value: Menu; label: string }[] = [
  { value: "scanner", label: "신호 스캐너" },
  { value: "trade-journal", label: "매매 기록" },
  { value: "position-sizing", label: "포지션 계산기" },
];

// 화면 전환 메뉴 - 작은 텍스트 탭. 신호 스캐너에서는 다른 두 화면만 보여준다(신호 스캐너로는 로고로도 돌아온다).
export function AppNav({ menu, onMenu }: { menu: Menu; onMenu: (menu: Menu) => void }) {
  return (
    <nav className={styles.nav} aria-label="화면 전환">
      {MENU_ITEMS.filter((item) => menu !== "scanner" || item.value !== "scanner").map((item) => (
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

function Logo() {
  return (
    <svg width="28" height="28" viewBox="0 0 64 64" aria-hidden="true">
      <path d="M49.58 15.27A25 25 0 1 0 49.58 48.73" fill="none" stroke="#10141a" strokeWidth="6"/>
      <path d="M42.52 21.63A15.5 15.5 0 1 0 42.52 42.37" fill="none" stroke="#10141a" strokeWidth="6"/>
      <polygon points="26.90,38.6 32.50,38.6 44.10,25.4 38.50,25.4" fill="#10141a"/>
      <polygon points="38.50,38.6 44.10,38.6 32.50,25.4 26.90,25.4" fill="#10141a"/>
    </svg>
  );
}

interface Props {
  onHome?: () => void;  // 로고를 누르면 신호 스캐너로. 신호 스캐너 자신은 넘기지 않는다
  left?: ReactNode;     // 로고 옆 (스캐너: 종목, 봉 간격)
  nav: ReactNode;       // <AppNav />
  actions?: ReactNode;  // 화면별 오른쪽 동작 (스캐너: 새로고침 아이콘 버튼)
}

// 모든 화면이 같이 쓰는 상단 바: 로고 + 왼쪽 정보 | 오른쪽 메뉴 탭 + 동작. 폰에서는 [로고 + 정보 + 동작] / [메뉴] 두 줄로 나눈다.
export default function AppTopBar({ onHome, left, nav, actions }: Props) {
  return (
    <header className={styles.bar}>
      <div className={styles.left}>
        <button type="button" className={styles.logo} aria-label="신호 스캐너로" title="신호 스캐너로" onClick={onHome}><Logo /></button>
        {left}
      </div>
      <div className={styles.right}>
        {nav}
        {actions}
      </div>
    </header>
  );
}
