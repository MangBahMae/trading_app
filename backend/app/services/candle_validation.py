"""고정 BTCUSDT 마감 일봉 전수 관찰 v1. 결과를 보기 전에 아래 규칙을 고정한다.

신호는 기존 엔진이 발행한 날의 유효 후보만 사용한다. 다음 봉 표시와 동시 롱·숏을 유지한다.
1/3/5/10봉 종가가 신호 종가 ±1% 밖이면 상승/하락, 경계 포함 안쪽이면 횡보다.
최초 반응은 원하는 방향의 경계를 처음 넘은 종가다. 일중 유리·불리폭은 다음 시가 기준이다.
맥락은 신호일까지의 10봉 종가 변화에 같은 경계를 쓴다. 직전 10개 마감 봉(당일 포함)의
(고가-저가)/종가 평균 3%를 변동성 경계로 쓴다. 이력이 부족하면 맥락을 미상으로 둔다.
선행 상승 뒤 +1%를 넘은 종가 중 봉당 로그 상승률이 직전 10봉보다 낮으면 상승 둔화다.
무신호는 양방향 모두 유효 후보가 없는 날이며 무효/참고만 있는 날도 포함한다.
층별 무신호 적중률은 대응하는 추세·변동성 층의 신호 수로 가중한다. 미상/대응 없는 층은
조건부 비교에서만 제외하고 지원된 신호/비교 날짜 수와 신호 적중률을 함께 반환한다.
겹침 민감도는 방향·기간별로 가장 이른 신호부터 사후 봉이 겹치지 않게 선택한다.
불확실성은 고정 시세의 첫날부터 30일씩 묶어 빈 구간도 포함해 1,000회 블록 재표집한
적중률의 2.5/97.5 백분위다. 경계에 걸친 의존성은 남을 수 있다. 표본 내 탐색용이다.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from math import log, log1p
from pathlib import Path
from random import Random
from statistics import median, quantiles

import pandas as pd

from app.services import dashboard
from app.services.signal_outcomes import DailyBar, OutcomePolicy, measure_daily_signal


FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/BTCUSDT_1d_2022-01-01_2026-10-28.csv"
AS_OF = datetime(2026, 10, 29, tzinfo=timezone.utc)
FIRST_DAY = date(2022, 1, 1)
POLICY = OutcomePolicy(neutral_band_pct=1.0)
CONTEXT_BARS = 10
VOLATILITY_CUT_PCT = 3.0
BLOCK_DAYS = 30
BOOTSTRAP_REPEATS = 1000
BOOTSTRAP_SEED = 20261205


@dataclass(frozen=True)
class Candidate:
    index: int
    day: date
    direction: str
    label: str
    next_bar: bool


@dataclass(frozen=True)
class Annotation:
    day: date
    label: str
    kind: str


@dataclass(frozen=True)
class FixedSample:
    bars: tuple[DailyBar, ...]
    signals: tuple[Candidate, ...]
    annotations: tuple[Annotation, ...]


def _adapt_frame(frame: pd.DataFrame) -> FixedSample:
    bars = tuple(DailyBar(r.open_time.date(), r.open, r.high, r.low, r.close)
                 for r in frame.itertuples(index=False))
    # 중간 결측을 메우거나 그 양쪽 봉을 이웃으로 취급해 신호를 생성하지 않는다.
    if any(b.day != a.day + timedelta(days=1) for a, b in zip(bars, bars[1:])):
        raise ValueError("고정 일봉의 날짜가 중복되거나 연속되지 않습니다")
    invalidated = []
    events = dashboard.candle_patterns.compute_candle_pattern_signals(frame, invalidated_log=invalidated)
    invalid_days = {row["index"] for row in invalidated}
    signals, annotations = [], []
    for index, entries in events.items():
        day = bars[index].day
        for event in entries:
            if event.direction in ("long", "short"):
                signals.append(Candidate(index, day, event.direction, event.text, bool(event.next_bar)))
            else:
                # 모양 참고는 무효 포함 어떤 후보도 없는 날에만 발행된다는 엔진 계약.
                kind = "invalidated" if index in invalid_days else "reference"
                annotations.append(Annotation(day, event.text, kind))
    return FixedSample(bars, tuple(signals), tuple(annotations))


@lru_cache(maxsize=1)
def load_fixed_sample() -> FixedSample:
    frame = pd.read_csv(FIXTURE, parse_dates=["open_time", "close_time"])
    opens = pd.to_datetime(frame.open_time, utc=True)
    closes = pd.to_datetime(frame.close_time, utc=True)
    if (frame.empty or opens.iloc[0].date() != FIRST_DAY
            or opens.iloc[-1].date() != AS_OF.date() - timedelta(days=1)
            or not (opens == opens.dt.normalize()).all()
            or not (closes == opens + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1)).all()):
        raise ValueError("고정 검증 기간의 마감 UTC 일봉이 필요합니다")
    return _adapt_frame(frame)


def _move(base: float, value: float) -> str:
    band = POLICY.neutral_band_pct / 100
    if value > base * (1 + band):
        return "up"
    if value < base * (1 - band):
        return "down"
    return "flat"


def _context(bars: tuple[DailyBar, ...], i: int) -> tuple[str, str, float | None]:
    if i < CONTEXT_BARS:
        return "unknown", "unknown", None
    prior = bars[i - CONTEXT_BARS].close
    close = bars[i].close
    trailing = bars[i - CONTEXT_BARS + 1:i + 1]
    volatility = sum(100 * (b.high - b.low) / b.close for b in trailing) / CONTEXT_BARS
    group = "high" if volatility >= VOLATILITY_CUT_PCT else "low"
    return _move(prior, close), group, log(close / prior) / CONTEXT_BARS


def _outcomes(bars, i, direction, as_of):
    # 공통 관찰 함수는 날짜 누락과 미마감을 따로 처리한다. 날짜/순서가 검증된 짧은 창만 전달한다.
    bar = bars[i]
    window = bars[i:i + POLICY.horizons[-1] + 1]
    observed = measure_daily_signal(window, signal_day=bar.day, direction=direction, as_of=as_of, policy=POLICY)
    favorable = "up" if direction == "long" else "down"
    rows = []
    for result in observed["outcomes"]:
        horizon = result["horizon_bars"]
        metrics = result["metrics"]
        row = dict(horizon=horizon, status=result["status"], move=None, return_pct=None,
                   next_open_return_pct=None, adverse_pct=None, favorable_pct=None,
                   reaction_bars=None, whole_path_flat=None)
        if metrics is not None:
            path = window[1:horizon + 1]
            # 공통 함수의 next-open 종가 라벨과 별도로, 이 연구의 신호 종가 기준을 적용한다.
            row.update(
                move=_move(bar.close, metrics["end_close"]),
                return_pct=metrics["signal_close_to_end_pct"],
                next_open_return_pct=metrics["next_open_to_end_pct"],
                adverse_pct=metrics["max_adverse_pct"],
                favorable_pct=metrics["max_favorable_pct"],
                reaction_bars=next((j for j, b in enumerate(path, 1) if _move(bar.close, b.close) == favorable), None),
                whole_path_flat=all(_move(bar.close, b.low) == _move(bar.close, b.high) == "flat" for b in path),
            )
        rows.append(row)
    return rows


@dataclass
class Observation:
    day: date
    trend: str
    volatility: str
    prior_daily_growth: float | None
    outcome: dict

    @property
    def stratum(self):
        return self.trend, self.volatility


def _percent(count, total):
    return 100 * count / total if total else None


def _median(values):
    values = list(values)
    return median(values) if values else None


def _matched(signals, controls, favorable):
    strata = defaultdict(Counter)
    for obs in controls:
        strata[obs.stratum][obs.outcome["move"]] += 1
    supported = [obs for obs in signals if obs.trend != "unknown" and obs.stratum in strata]
    weights = Counter(obs.stratum for obs in supported)
    weighted_hits = 0.0
    control_n = 0
    for key, n in weights.items():
        pool = strata[key]
        pool_size = sum(pool.values())
        control_n += pool_size
        weighted_hits += n * pool[favorable] / pool_size
    return dict(matched_n=control_n, matched_signal_n=len(supported),
                matched_hit_pct=_percent(weighted_hits, len(supported)),
                matched_signal_hit_pct=_percent(sum(o.outcome["move"] == favorable for o in supported), len(supported)))


def _overlap(signals, favorable, horizon, first_day, last_day):
    n_blocks = (last_day - first_day).days // BLOCK_DAYS + 1
    totals = [0] * n_blocks
    hits = [0] * n_blocks
    last_end = None
    distinct_n = distinct_hits = 0
    for obs in signals:
        block = (obs.day - first_day).days // BLOCK_DAYS
        hit = obs.outcome["move"] == favorable
        totals[block] += 1
        hits[block] += hit
        # 사용한 결과 봉은 t+1..t+h. 다음 신호일 t+h의 관찰은 t+h+1부터 시작한다.
        if last_end is None or obs.day >= last_end:
            distinct_n += 1
            distinct_hits += hit
            last_end = obs.day + timedelta(days=horizon)
    interval = None
    if sum(n > 0 for n in totals) >= 2:
        rng = Random(BOOTSTRAP_SEED)
        rates = []
        for _ in range(BOOTSTRAP_REPEATS):
            blocks = rng.choices(range(n_blocks), k=n_blocks)
            n = sum(totals[b] for b in blocks)
            if n:
                rates.append(100 * sum(hits[b] for b in blocks) / n)
        if len(rates) >= 2:
            limits = quantiles(rates, n=40, method="inclusive")
            interval = [limits[0], limits[-1]]
    return dict(nonoverlap_n=distinct_n, nonoverlap_hit_pct=_percent(distinct_hits, distinct_n),
                block_ci95_pct=interval)


def _trend_counts(signals, controls):
    def counts(group):
        moves = Counter(obs.outcome["move"] for obs in group)
        return dict(n=sum(moves.values()), up=moves["up"], flat=moves["flat"], down=moves["down"])

    by_trend = {}
    for trend in ("up", "flat", "down", "unknown"):
        selected = [o for o in signals if o.trend == trend]
        same_trend_controls = [o for o in controls if o.trend == trend]
        by_trend[trend] = {**counts(selected), "control": counts(same_trend_controls)}
    ascents = [o for o in signals if o.trend == "up"]
    slower = sum(o.outcome["move"] == "up" and
                 log1p(o.outcome["return_pct"] / 100) / o.outcome["horizon"] < o.prior_daily_growth
                 for o in ascents)
    return by_trend, {**by_trend["up"], "slowing": slower}


def _summarize(observations, control_rows, direction, horizon, first_day, last_day):
    statuses = Counter(o.outcome["status"] for o in observations)
    signals = [o for o in observations if o.outcome["status"] == "complete"]
    controls = [o for o in control_rows if o.outcome["status"] == "complete"]
    favorable = "up" if direction == "long" else "down"
    moves = Counter(o.outcome["move"] for o in signals)
    reactions = [o.outcome["reaction_bars"] for o in signals if o.outcome["reaction_bars"] is not None]
    by_trend, prior_up = _trend_counts(signals, controls)
    # 상승 중 숏 경고 뒤에도 추가 상승했는지, 처음 하락하기까지 며칠 걸렸는지 같은 표본에서 확인한다.
    uptrend = [o.outcome for o in signals if o.trend == "up"]
    up_field = "adverse_pct" if direction == "short" else "favorable_pct"
    prior_up["median_max_up_pct"] = _median(o[up_field] for o in uptrend)
    prior_reactions = [o["reaction_bars"] for o in uptrend if o["reaction_bars"] is not None]
    prior_up["responded"] = len(prior_reactions)
    prior_up["median_reaction_bars"] = _median(prior_reactions)
    return dict(direction=direction, horizon=horizon, total=len(observations), complete=len(signals),
                pending=statuses["pending"], missing_data=statuses["missing_data"],
                up=moves["up"], flat=moves["flat"], down=moves["down"],
                hit_pct=_percent(moves[favorable], len(signals)),
                whole_path_flat=sum(o.outcome["whole_path_flat"] for o in signals),
                median_adverse_pct=_median(o.outcome["adverse_pct"] for o in signals),
                median_favorable_pct=_median(o.outcome["favorable_pct"] for o in signals),
                responded=len(reactions), median_reaction_bars=_median(reactions),
                control_total=len(control_rows), control_n=len(controls),
                control_hit_pct=_percent(sum(o.outcome["move"] == favorable for o in controls), len(controls)),
                **_matched(signals, controls, favorable),
                **_overlap(signals, favorable, horizon, first_day, last_day),
                prior_up=prior_up, by_trend=by_trend)


def _bar_json(b):
    return dict(day=b.day.isoformat(), open=b.open, high=b.high, low=b.low, close=b.close)


@lru_cache(maxsize=1)
def get_observation_report() -> dict:
    sample = load_fixed_sample()
    bars = sample.bars
    by_index = defaultdict(list)
    for event in sample.signals:
        by_index[event.index].append(event)
    signal_rows, control_rows = defaultdict(list), defaultdict(list)
    cases = []
    for i, bar in enumerate(bars):
        trend, volatility, prior_daily_growth = _context(bars, i)
        events = by_index.get(i, [])
        # 유효 신호일은 반대 방향 무신호 비교군에도 넣지 않는다.
        tasks = [(s.direction, s) for s in events] if events else [("long", None), ("short", None)]
        for direction, event in tasks:
            outcomes = _outcomes(bars, i, direction, AS_OF)
            target = signal_rows if event else control_rows
            for row in outcomes:
                target[direction, row["horizon"]].append(Observation(bar.day, trend, volatility, prior_daily_growth, row))
            if event:
                path = [_bar_json(b) for b in bars[i:i + POLICY.horizons[-1] + 1]]
                cases.append(dict(day=bar.day.isoformat(), direction=direction, label=event.label,
                                  next_bar=event.next_bar, prior_trend=trend, volatility=volatility,
                                  close=bar.close, path=path, outcomes=outcomes))
    rows = [_summarize(signal_rows[d, h], control_rows[d, h], d, h, bars[0].day, bars[-1].day)
            for d in ("long", "short") for h in POLICY.horizons]
    counts = Counter(s.direction for s in sample.signals)
    annotation_counts = Counter(a.kind for a in sample.annotations)
    return dict(
        dataset=dict(symbol="BTCUSDT", first_day=bars[0].day.isoformat(), last_day=bars[-1].day.isoformat(),
                     bars=len(bars), as_of_utc=AS_OF.isoformat(), source=FIXTURE.name),
        policy=dict(version="candle-validation-v1", horizons=list(POLICY.horizons),
                    neutral_band_pct=POLICY.neutral_band_pct, context_bars=CONTEXT_BARS,
                    volatility_cut_pct=VOLATILITY_CUT_PCT, block_days=BLOCK_DAYS,
                    bootstrap_repeats=BOOTSTRAP_REPEATS, bootstrap_seed=BOOTSTRAP_SEED),
        counts=dict(long=counts["long"], short=counts["short"], no_signal_days=len(bars) - len(by_index),
                    simultaneous_days=sum(len(events) > 1 for events in by_index.values()),
                    invalidated=annotation_counts["invalidated"], reference=annotation_counts["reference"]),
        rows=rows, cases=cases,
        annotations=[dict(day=a.day.isoformat(), label=a.label, kind=a.kind) for a in sample.annotations],
    )
