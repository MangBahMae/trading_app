import styles from "./PatternSwitch.module.css";

interface Props {
  label: string;   // 예: "패턴" -> 접근성 이름 "패턴 켜짐"
  on: boolean;
  onChange: (on: boolean) => void;
}

// 차트에 겹쳐 그리는 것(더블바텀/더블탑 선, 제안 존, 롱 진행선)을 켜고 끄는 버튼. 지표 버튼과 섞이지 않게 기간 바에 따로 둔다.
// 패널의 근거 문구와는 무관하다. 폰에서는 켜짐/꺼짐 글자를 숨기고 스위치 모양만 남긴다.
export default function PatternSwitch({ label, on, onChange }: Props) {
  const state = on ? "켜짐" : "꺼짐";
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={`${label} ${state}`}
      className={on ? styles.on : styles.off} onClick={() => onChange(!on)}>
      <span className={styles.track} aria-hidden="true"><span className={styles.knob} /></span>
      <span>{label}<span className={styles.state}> {state}</span></span>
    </button>
  );
}
