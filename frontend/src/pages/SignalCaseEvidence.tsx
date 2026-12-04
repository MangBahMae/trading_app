import { useState } from "react";
import type { SignalCase } from "../api/candleValidation";
import styles from "./CandleValidation.module.css";

const dayMs = 86_400_000;
const price = (value: number) => value.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
const moveLabels = { up: "상승", flat: "횡보", down: "하락", unknown: "자료 부족" };

function EvidenceChart({ sample, horizon }: { sample: SignalCase; horizon: number }) {
  const origin = Date.parse(sample.day);
  const days = Array.from({ length: horizon + 1 }, (_, i) => new Date(origin + i * dayMs).toISOString().slice(0, 10));
  const bars = days.map(day => sample.path.find(bar => bar.day === day));
  const available = bars.filter(bar => bar !== undefined);
  if (!available.length) return <p>이 사례의 일봉 가격 자료가 없습니다.</p>;
  const low = Math.min(...available.map(b => b.low), sample.close);
  const high = Math.max(...available.map(b => b.high), sample.close);
  const y = (value: number) => high === low ? 50 : 5 + 90 * (high - value) / (high - low);
  return (
    <>
      <figure className={styles.chart}>
        <figcaption>일봉 고가·저가와 몸통 <span>USDT</span></figcaption>
        <div className={styles.chartGrid} aria-label={`${sample.day} 신호봉부터 ${horizon}봉까지의 가격 경로`} role="img">
          <div className={styles.axis}><span>{price(high)}</span><span>{price(low)}</span></div>
          <div className={styles.plot}>
            <div className={styles.baseline} style={{ top: `${y(sample.close)}%` }} />
            {bars.map((bar, i) => <div className={styles.slot} key={days[i]}>
              {bar ? <div className={bar.close >= bar.open ? styles.bull : styles.bear}>
                <i className={styles.wick} style={{ top: `${y(bar.high)}%`, height: `${y(bar.low) - y(bar.high)}%` }} />
                <i className={styles.body} style={{ top: `${y(Math.max(bar.open, bar.close))}%`, height: `${Math.abs(y(bar.close) - y(bar.open))}%` }} />
              </div> : <span className={styles.absent}>—</span>}
            </div>)}
          </div>
        </div>
        <div className={styles.axisDates}><span>신호봉 · {sample.day}</span><span>+{horizon}봉 · {days[horizon]}</span></div>
      </figure>
      <details className={styles.prices}>
        <summary>일자별 시가·고가·저가·종가 보기</summary>
        <div className={styles.tableScroll}><table className={styles.table}>
          <thead><tr><th>UTC 날짜</th><th>시가</th><th>고가</th><th>저가</th><th>종가</th></tr></thead>
          <tbody>{bars.map((bar, i) => <tr key={days[i]}><th scope="row">{days[i]}</th>
            {bar ? <><td>{price(bar.open)}</td><td>{price(bar.high)}</td><td>{price(bar.low)}</td><td>{price(bar.close)}</td></> : <td colSpan={4}>관측 자료 없음</td>}
          </tr>)}</tbody>
        </table></div>
      </details>
    </>
  );
}

export default function SignalCaseEvidence({ cases, horizon }: { cases: SignalCase[]; horizon: number }) {
  const [selectedDay, setSelectedDay] = useState("");
  const sample = cases.find(c => c.day === selectedDay) ?? cases[0];
  const outcome = sample?.outcomes.find(o => o.horizon === horizon);
  return (
    <section className={styles.card} aria-label="개별 신호 근거">
      <h3>개별 신호 근거</h3>
      {sample ? <>
        <label className={styles.casePicker}>신호 발행일
          <select value={sample.day} onChange={e => setSelectedDay(e.target.value)}>
            {cases.map(c => <option key={c.day} value={c.day}>{c.day} · {c.label}</option>)}
          </select>
        </label>
        <p>직전 추세 {moveLabels[sample.prior_trend]} · 신호봉 종가 {price(sample.close)} USDT</p>
        <EvidenceChart sample={sample} horizon={horizon} />
        {outcome?.move != null && outcome.status === "complete" ?
          <p>{horizon}봉 뒤 {moveLabels[outcome.move]} · 종가 변화 {outcome.return_pct?.toFixed(2)}% · 최대 불리폭 {outcome.adverse_pct?.toFixed(2)}% · 첫 반응 {outcome.reaction_bars === null ? "없음" : `${outcome.reaction_bars}봉`}</p>
          : <p>{outcome?.status === "pending" ? "관찰 기간이 아직 마감되지 않았습니다." : "이 기간의 결과를 계산할 자료가 부족합니다."}</p>}
      </> : <p>이 방향으로 발행된 신호가 없습니다.</p>}
    </section>
  );
}
