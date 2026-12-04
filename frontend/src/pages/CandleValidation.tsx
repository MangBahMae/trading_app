import { useEffect, useState } from "react";
import { getCandleValidation } from "../api/candleValidation";
import type { Direction, HorizonRow, Move, Observations, TradeReport, Trend, ValidationReport } from "../api/candleValidation";
import SignalCaseEvidence from "./SignalCaseEvidence";
import styles from "./CandleValidation.module.css";

const directionLabel: Record<Direction, string> = { long: "롱", short: "숏" };
const moveLabel: Record<Move, string> = { up: "상승", flat: "횡보", down: "하락" };
const moves: Move[] = ["up", "flat", "down"];
const trends: Trend[] = [...moves, "unknown"];
const pct = (value: number | null, digits = 1) => value === null ? "—" : `${value.toFixed(digits)}%`;
const ratio = (count: number, n: number) => n ? pct(100 * count / n) : "—";

function Comparison({ row, blockDays }: { row: HorizonRow; blockDays: number }) {
  const interval = row.block_ci95_pct;
  return (
    <section className={styles.card} aria-label="방향 적중률 비교">
      <h3>방향 적중률 비교</h3>
      <p>확정된 사례 중 {row.direction === "long" ? "상승" : "하락"} 마감한 비율</p>
      <table className={styles.table}>
        <thead><tr><th>관찰 대상</th><th>표본</th><th>적중률</th></tr></thead>
        <tbody>
          <tr><th>전체 신호</th><td>{row.complete}</td><td>{pct(row.hit_pct)}</td></tr>
          <tr><th>전체 무신호일</th><td>{row.control_n}</td><td>{pct(row.control_hit_pct)}</td></tr>
          <tr><th>조건 비교에 포함된 신호</th><td>{row.matched_signal_n}</td><td>{pct(row.matched_signal_hit_pct)}</td></tr>
          <tr><th>조건을 맞춘 무신호일</th><td>{row.matched_n}</td><td>{pct(row.matched_hit_pct)}</td></tr>
          <tr><th>기간이 겹치지 않는 신호</th><td>{row.nonoverlap_n}</td><td>{pct(row.nonoverlap_hit_pct)}</td></tr>
        </tbody>
      </table>
      <p>조건 비교는 신호 {row.matched_signal_n}건의 직전 추세·변동성 분포로 무신호일 적중률을 가중합니다.</p>
      <p>전체 신호 적중률의 {blockDays}일 블록 재표집 95% 구간 <strong>{interval ? `${pct(interval[0])} ~ ${pct(interval[1])}` : "산출 불가"}</strong></p>
    </section>
  );
}

function Movement({ row, band }: { row: HorizonRow; band: number }) {
  return (
    <section className={styles.card} aria-label="종가와 중간 경로">
      <h3>{row.horizon}봉 뒤 종가와 중간 경로</h3>
      <p>신호봉 종가 대비 ±{band}% 이내를 횡보로 집계합니다.</p>
      <div className={styles.distribution} aria-hidden="true">
        {row.complete > 0 && moves.map(move => <i key={move} className={styles[move]} style={{ width: ratio(row[move], row.complete) }} />)}
      </div>
      <dl className={styles.distributionKey}>
        {moves.map(move => <div key={move}><dt><i className={styles[move]} />{moveLabel[move]}</dt><dd>{ratio(row[move], row.complete)} <small>{row[move]}건</small></dd></div>)}
      </dl>
      <dl className={styles.metrics}>
        <div><dt>최대 불리폭 중앙값</dt><dd>{pct(row.median_adverse_pct)}</dd></div>
        <div><dt>최대 유리폭 중앙값</dt><dd>{pct(row.median_favorable_pct)}</dd></div>
        <div><dt>유리한 첫 종가까지 중앙값</dt><dd>{row.median_reaction_bars === null ? "—" : `${row.median_reaction_bars}봉`}</dd></div>
        <div><dt>반응 / 미반응</dt><dd>{row.responded} / {row.complete - row.responded}건</dd></div>
      </dl>
      <p>변동폭은 다음 시가부터의 고가·저가로 측정합니다. 반응 시간은 신호 종가에서 유리하게 {band}%를 넘은 사례 기준입니다. 신호 종가 ±{band}% 안에 경로 전체가 머문 사례는 {row.whole_path_flat}건입니다.</p>
    </section>
  );
}

function TrendTable({ row, context }: { row: HorizonRow; context: number }) {
  return (
    <section className={styles.card} aria-label="직전 추세별 결과">
      <h3>직전 추세별 결과</h3>
      <p>신호일 종가를 {context}봉 전 종가와 비교했습니다. 이후 방향은 {row.horizon}봉 뒤 종가 기준입니다.</p>
      <div className={styles.tableScroll}><table className={styles.table}>
        <thead><tr><th>직전 추세</th><th>확정</th><th>이후 상승</th><th>횡보</th><th>하락</th><th>무신호 적중률 (표본)</th></tr></thead>
        <tbody>{trends.map(trend => {
          const group = row.by_trend[trend];
          const hits = group.control[row.direction === "long" ? "up" : "down"];
          return <tr key={trend}><th>{trend === "unknown" ? "자료 부족" : moveLabel[trend]}</th><td>{group.n}</td><td>{group.up}</td><td>{group.flat}</td><td>{group.down}</td><td>{ratio(hits, group.control.n)} ({group.control.n})</td></tr>;
        })}</tbody>
      </table></div>
      {row.direction === "short" && <>
        <p className={styles.note}>직전 상승 중 숏 {row.prior_up.n}건 가운데 {row.prior_up.down}건({ratio(row.prior_up.down, row.prior_up.n)})이 하락 마감했습니다. 같은 선행 상승 무신호일은 {row.prior_up.control.n}일 중 {row.prior_up.control.down}일({ratio(row.prior_up.control.down, row.prior_up.control.n)})입니다. 상승 마감 {row.prior_up.up}건 중 {row.prior_up.slowing}건은 봉당 상승 속도가 둔화됐습니다.</p>
        <p>다음 시가에서 기간 중 고가까지 추가 상승폭 중앙값은 {pct(row.prior_up.median_max_up_pct, 2)}입니다. 기간 중 하락 반응 {row.prior_up.responded}건의 첫 반응 시차 중앙값은 {row.prior_up.median_reaction_bars === null ? "산출 불가" : `${row.prior_up.median_reaction_bars}봉`}입니다.</p>
      </>}
    </section>
  );
}

function ObservationPanel({ report }: { report: Observations }) {
  const [direction, setDirection] = useState<Direction>("long");
  const [horizon, setHorizon] = useState(1);
  const { counts, policy } = report;
  const row = report.rows.find(r => r.direction === direction && r.horizon === horizon);
  return (
    <>
      <div className={styles.filters}>
        <div role="group" aria-label="신호 방향">
          {(["long", "short"] as const).map(d => <button type="button" aria-pressed={direction === d} key={d} onClick={() => setDirection(d)}>{directionLabel[d]} 신호 <span>{counts[d]}</span></button>)}
        </div>
        <div role="group" aria-label="관찰 기간">
          {policy.horizons.map(h => <button type="button" aria-pressed={horizon === h} key={h} onClick={() => setHorizon(h)}>{h}봉</button>)}
        </div>
      </div>
      {row ? <>
        <div className={styles.heading}>
          <h2>{directionLabel[direction]} 신호 · {horizon}봉 관찰</h2>
          <p>전체 {row.total}건 · 확정 {row.complete}건 · 미확정 {row.pending}건 · 자료 누락 {row.missing_data}건</p>
        </div>
        <div className={styles.grid}>
          <Movement row={row} band={policy.neutral_band_pct} />
          <Comparison row={row} blockDays={policy.block_days} />
          <TrendTable row={row} context={policy.context_bars} />
          <SignalCaseEvidence key={direction} cases={report.cases.filter(c => c.direction === direction)} horizon={horizon} />
        </div>
      </> : <p role="status">선택한 방향과 기간의 관찰 결과가 없습니다.</p>}
      <details className={styles.method}>
        <summary>집계 기준과 표본 범위</summary>
        <p>원래 신호가 발행된 UTC 일봉 마감 이후부터 셉니다. 같은 날 양방향 신호 {counts.simultaneous_days}일은 방향별로 포함했습니다. 무효 {counts.invalidated}건과 참고 {counts.reference}건은 유효 신호 집계에서 제외했습니다. 유효 신호가 없는 날은 {counts.no_signal_days}일입니다.</p>
        <p>조건 비교는 직전 {policy.context_bars}봉의 추세와 일중 변동성 {policy.volatility_cut_pct}% 경계를 사용합니다. 연속 신호는 관찰 기간을 공유할 수 있습니다. 기존 개발에 사용한 고정 일봉에서 측정한 탐색 결과입니다.</p>
        <p>고정 자료 · {report.dataset.source}</p>
      </details>
    </>
  );
}

function TradesPanel({ report }: { report: TradeReport }) {
  const [id, setId] = useState<"all" | "early" | "late">("all");
  const policy = report.policy;
  const segmentLabel = { all: "전체 기간", early: `시간순 앞 ${policy.early_sample_pct}%`, late: `시간순 뒤 ${100 - policy.early_sample_pct}%` };
  const segment = report.segments.find(s => s.id === id);
  return (
    <>
      <div className={styles.filters}><div role="group" aria-label="매매 표본 기간">
        {(["all", "early", "late"] as const).map(value => <button type="button" key={value} aria-pressed={id === value} onClick={() => setId(value)}>{segmentLabel[value]}</button>)}
      </div></div>
      {segment ? <>
        <div className={styles.heading}><h2>비용 후 모의매매 성과</h2><p>{segment.start_day} ~ {segment.end_day} UTC</p></div>
        <div className={styles.grid}>
          <section className={styles.card}>
            <h3>{segmentLabel[id]} · 청산 {segment.closed}건</h3>
            <p>승률의 분모는 청산한 거래이며, 비용을 차감한 수익이 양수일 때 승리로 셉니다.</p>
            <table className={styles.table}><thead><tr><th>방향</th><th>청산</th><th>승리</th><th>승률</th><th>평균 순수익률</th></tr></thead>
              <tbody>{(["all", "long", "short"] as const).map(dir => {
                const stats = dir === "all" ? segment : segment.by_direction[dir];
                return <tr key={dir}><th>{dir === "all" ? "전체" : directionLabel[dir]}</th><td>{stats.closed}</td><td>{stats.wins}</td><td>{pct(stats.net_win_rate_pct)}</td><td>{pct(stats.mean_net_return_pct, 2)}</td></tr>;
              })}</tbody>
            </table>
            <p>건당 비용 전 평균 {pct(segment.mean_gross_return_pct, 2)} · 패배 {segment.losses}건 · 손익 없음 {segment.breakeven}건</p>
          </section>
          <section className={styles.card}>
            <h3>거래 표본과 제외 사유</h3>
            <dl className={styles.metrics}>
              <div><dt>후보 신호</dt><dd>{segment.signals}건</dd></div>
              <div><dt>보유 기간 중복</dt><dd>{segment.skipped_overlap}건</dd></div>
              <div><dt>같은 날 양방향</dt><dd>{segment.skipped_conflict}건</dd></div>
              <div><dt>분할 경계 제외</dt><dd>{segment.excluded_boundary}건</dd></div>
              <div><dt>미확정</dt><dd>{segment.pending}건</dd></div>
              <div><dt>자료 누락</dt><dd>{segment.missing_data}건</dd></div>
            </dl>
            <p>{report.split_day}부터 시간순 뒤 구간입니다. 분할 경계에 걸치는 관찰은 제외합니다.</p>
          </section>
        </div>
      </> : <p role="status">선택한 기간에 집계된 거래 표본이 없습니다.</p>}
      <section className={styles.method}>
        <h3>고정 매매 규칙</h3>
        <p>다음 시가 진입 · {policy.stop_pct}% 손절 · {policy.target_pct}% 익절 · 최대 {policy.max_bars}봉 보유 후 종가 청산. 시가가 기준을 넘으면 시가에 체결하고, 같은 봉에서 두 기준을 모두 만나면 손절을 먼저 적용합니다.</p>
        <p>한 번에 한 포지션만 보유합니다. 편도 수수료 {policy.fee_pct_per_side}%, 슬리피지 {policy.slippage_pct_per_side}%를 적용합니다. 무레버리지 모형이며 펀딩 비용은 제외합니다.</p>
      </section>
    </>
  );
}

export default function CandleValidation() {
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [view, setView] = useState<"observation" | "trade">("observation");
  useEffect(() => {
    const controller = new AbortController();
    getCandleValidation(controller.signal)
      .then(data => { if (!controller.signal.aborted) setReport(data); })
      .catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "집계를 불러오지 못했습니다."); });
    return () => controller.abort();
  }, [attempt]);
  const dataset = report?.observations.dataset;
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <div><h1>캔들 신호 검증</h1><p>{dataset ? `${dataset.symbol} · 고정 일봉 ${dataset.bars.toLocaleString("ko-KR")}개` : "BTCUSDT · 고정 일봉"}</p></div>
        {dataset && <p>{dataset.first_day} ~ {dataset.last_day} UTC</p>}
      </header>
      {error ? <div className={styles.message} role="alert">{error} <button type="button" onClick={() => { setError(""); setAttempt(a => a + 1); }}>다시 시도</button></div>
        : !report ? <p className={styles.message} role="status">고정 일봉의 집계를 불러오는 중입니다.</p>
        : <>
          <div className={styles.views} role="group" aria-label="검증 종류">
            <button type="button" aria-pressed={view === "observation"} onClick={() => setView("observation")}>신호 이후 방향</button>
            <button type="button" aria-pressed={view === "trade"} onClick={() => setView("trade")}>비용 후 모의매매</button>
          </div>
          {view === "observation" ? <ObservationPanel report={report.observations} /> : <TradesPanel report={report.trades} />}
        </>}
    </main>
  );
}
