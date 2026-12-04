"""기존 엔진 발행일, 비교 분모, 가격 기준과 표본 끝을 독립적으로 검산한다."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json

import pandas as pd
import pytest

from app.services import candle_validation as validation
from app.services.signal_outcomes import DailyBar


def test_candidates_equal_existing_engine_on_publication_day(frozen_daily_data):
    engine = validation.dashboard.candle_patterns
    events = engine.compute_candle_pattern_signals(frozen_daily_data)
    expected = [(i, s.direction, s.text, s.next_bar) for i, signals in events.items()
                for s in signals if s.direction in ("long", "short")]
    sample = validation.load_fixed_sample()
    assert [(s.index, s.direction, s.label, s.next_bar) for s in sample.signals] == expected
    assert all(s.day == sample.bars[s.index].day for s in sample.signals)
    report = validation.get_observation_report()
    assert report["counts"] == dict(long=150, short=72, simultaneous_days=21,
                                    no_signal_days=1561, invalidated=67, reference=117)
    assert len(report["cases"]) == len(expected)
    assert len(report["annotations"]) == len(sample.annotations)
    json.dumps(report, allow_nan=False)


def test_next_bar_and_simultaneous_events_stable_when_later_prices_removed(frozen_daily_data):
    sample = validation.load_fixed_sample()
    counts = Counter(s.day for s in sample.signals)
    indices = {next(s.index for s in sample.signals if s.next_bar),
               next(s.index for s in sample.signals if counts[s.day] == 2)}
    for i in indices:
        prefix = validation._adapt_frame(frozen_daily_data.iloc[:i + 1])
        assert prefix.signals == tuple(s for s in sample.signals if s.index <= i)
        assert prefix.annotations == tuple(s for s in sample.annotations if s.day <= sample.bars[i].day)
        assert validation._context(prefix.bars, i) == validation._context(sample.bars, i)


@pytest.mark.parametrize("direction", ["long", "short"])
def test_full_sample_and_weighted_controls_against_independent_close_calculation(direction):
    report = validation.get_observation_report()
    sample = validation.load_fixed_sample()
    bars = sample.bars
    candidates = {s.index for s in sample.signals if s.direction == direction}
    signal_days = {s.index for s in sample.signals}
    for row in (r for r in report["rows"] if r["direction"] == direction):
        h = row["horizon"]
        successes = "up" if direction == "long" else "down"
        moves = Counter()
        control_moves = Counter()
        weights = Counter()
        matched = defaultdict(Counter)
        for i in range(len(bars) - h):
            base, end = bars[i].close, bars[i + h].close
            move = "up" if end > base * 1.01 else "down" if end < base * .99 else "flat"
            if i in candidates:
                moves[move] += 1
            elif i not in signal_days:
                control_moves[move] += 1
            if i >= 10:
                old = bars[i - 10].close
                trend = "up" if base > old * 1.01 else "down" if base < old * .99 else "flat"
                high_vol = sum((b.high - b.low) / b.close for b in bars[i - 9:i + 1]) / 10 >= .03
                if i in candidates:
                    weights[trend, high_vol] += 1
                elif i not in signal_days:
                    matched[trend, high_vol][move] += 1
        assert {m: row[m] for m in ("up", "flat", "down")} == {m: moves[m] for m in ("up", "flat", "down")}
        assert row["complete"] + row["pending"] + row["missing_data"] == len(candidates)
        assert row["complete"] == sum(moves.values())
        assert row["control_n"] == sum(control_moves.values())
        assert row["control_hit_pct"] == pytest.approx(100 * control_moves[successes] / row["control_n"])
        assert row["matched_signal_n"] == sum(weights.values())
        weighted = sum(n * matched[key][successes] / sum(matched[key].values()) for key, n in weights.items())
        assert row["matched_hit_pct"] == pytest.approx(100 * weighted / sum(weights.values()))
        assert row["matched_n"] == sum(sum(matched[key].values()) for key in weights)


def test_signal_close_and_next_open_metrics_remain_separate():
    start = date(2026, 1, 1)
    # 다음 시가 110, 첫 종가 101은 신호 종가 기준 경계. 둘째 날 장중 110까지 찍어도 종가 100.
    ohlc = [(100, 180, 80, 100), (110, 111, 99, 101), (101, 110, 98, 100), (100, 104, 96, 103)]
    bars = tuple(DailyBar(start + timedelta(days=i), *prices) for i, prices in enumerate(ohlc))
    cutoff = datetime(2026, 1, 5, tzinfo=timezone.utc)
    one, three, five, ten = validation._outcomes(bars, 0, "long", cutoff)
    assert one["move"] == "flat"
    assert one["next_open_return_pct"] < 0 < one["return_pct"]
    assert one["reaction_bars"] is None and not one["whole_path_flat"]
    assert three["move"] == "up" and three["reaction_bars"] == 3
    assert three["adverse_pct"] == pytest.approx((1 - 96 / 110) * 100)
    assert all(r["status"] == "pending" and r["move"] is None for r in (five, ten))


def test_broken_fixed_series_cannot_treat_distant_days_as_neighbors(frozen_daily_data):
    with pytest.raises(ValueError, match="연속"):
        validation._adapt_frame(pd.concat([frozen_daily_data.iloc[:10], frozen_daily_data.iloc[11:15]]))


def test_slowing_and_disjoint_counts_exclude_ineligible_cases():
    def signal(day, trend, volatility, ret, growth):
        move = "up" if ret > 1 else "down" if ret < -1 else "flat"
        return validation.Observation(date(2026, 1, day), trend, volatility, growth,
                                      {"move": move, "horizon": 3, "return_pct": ret})

    signals = [signal(1, "up", "low", 3., .05), signal(2, "up", "high", 6., .001),
               signal(4, "down", "low", -3., -.01), signal(6, "unknown", "unknown", 2., None)]
    controls = [signal(9, "up", "low", 0., .03), signal(10, "down", "low", -3., -.01)]
    by_trend, prior = validation._trend_counts(signals, controls)
    assert prior["slowing"] == 1 and prior["up"] == 2
    assert by_trend["unknown"]["n"] == 1 and prior["control"]["n"] == 1
    matched = validation._matched(signals, controls, "up")
    assert matched == dict(matched_n=2, matched_signal_n=2, matched_hit_pct=0, matched_signal_hit_pct=50)
    overlap = validation._overlap(signals, "up", 3, signals[0].day, controls[-1].day)
    assert overlap == dict(nonoverlap_n=2, nonoverlap_hit_pct=50, block_ci95_pct=None)
