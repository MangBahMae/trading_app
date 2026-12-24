import styles from "./PatternSwitch.module.css";

// 차트 위 더블바텀/더블탑 선을 켜고 끄는 버튼. 지표 버튼과 섞이지 않게 기간 바에 따로 둔다. 패널의 근거 문구와는 무관하다.
export default function PatternSwitch({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} className={on ? styles.on : styles.off} onClick={() => onChange(!on)}>
      <span className={styles.track} aria-hidden="true"><span className={styles.knob} /></span>
      패턴 {on ? "켜짐" : "꺼짐"}
    </button>
  );
}
