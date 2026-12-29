"""거래량 돌파 롱(volume_breakout.py) - docs/signal-redesign-spec.md 2-1e."""
from collections import Counter

import numpy as np
import pandas as pd
import pytest

import feature_flags  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import golden_support
import ma_regime
import trend_risk
import volume_breakout as vb
from signal_types import Signal


# --- 기준 코드 (고치지 않는다)
def volume_breakouts(close, high, volume, ema200):
    """{신호 행: 거래량 배수}"""
    out = {}
    for i in range(20, len(close)):
        if ema200[i] != ema200[i] or min(volume[i-20:i+1]) <= 0:
            continue
        ratio = volume[i] / (sum(volume[i-20:i]) / 20)
        if close[i] > ema200[i] and close[i] > max(high[i-20:i]) and ratio > 1.5:
            out[i] = ratio
    return out


def reference(df):
    return volume_breakouts(*(df[col].tolist() for col in ("close", "high", "volume", "EMA200")))


# --- 기준 코드와 같은 결과
@pytest.mark.parametrize("data", ["frozen_daily_data", "extended_daily_data"])
def test_matches_the_reference_code_on_real_candles(request, data):
    df = ma_regime.compute_ma_regime(request.getfixturevalue(data))
    assert vb.find_breakouts(df) == reference(df) != {}


def test_matches_the_reference_code_on_random_candles():
    total = 0
    for seed in range(8):
        rng = np.random.default_rng(seed)
        close = 1000 * np.exp(np.cumsum(rng.normal(0.001, 0.03, 1000)))
        volume = rng.lognormal(0, 0.6, 1000) * (rng.random(1000) > 0.005)       # 가끔 거래량이 0인 날
        df = ma_regime.compute_ma_regime(pd.DataFrame({
            "open_time": pd.date_range("2020-01-01", periods=1000, tz="UTC"), "open": close, "high": close * 1.01, "low": close * 0.99,
            "close": close, "volume": volume}))
        found = vb.find_breakouts(df)
        assert found == reference(df)
        total += len(found)
    assert total >= 50


# --- 경계값. 앞 20일: 고가 100, 거래량 10
def run(close=101.0, volume=20.0, ema200=90.0, before=(10.0,) * 20):
    df = pd.DataFrame({"close": [95.0] * 20 + [close], "high": [100.0] * 20 + [close + 5], "volume": [*before, volume], "EMA200": ema200})
    found = vb.find_breakouts(df)
    assert found == reference(df)
    return found


def test_constants():
    assert (vb.LOOKBACK_DAYS, vb.VOLUME_RATIO_MIN) == (20, 1.5)
    assert feature_flags.ENABLE_VOLUME_BREAKOUT is True


@pytest.mark.parametrize(("change", "hit"), [
    ({}, True),
    ({"volume": 15.0}, False), ({"volume": 15.01}, True),                                 # 정확히 1.5배
    ({"close": 100.0}, False), ({"close": 100.01}, True),                                 # 종가 = 앞 20일 최고가
    ({"ema200": 101.0}, False), ({"ema200": 100.99}, True), ({"ema200": np.nan}, False),  # 종가 = EMA200
    ({"before": (0.0,) + (10.0,) * 19}, False), ({"volume": 0.0}, False),                 # 거래량이 0인 날
])
def test_boundaries(change, hit):
    assert bool(run(**change)) is hit


def test_needs_twenty_days_before_and_ignores_the_day_before_them():
    df = pd.DataFrame({"close": [95.0] * 20 + [101.0], "high": 100.0, "volume": [10.0] * 20 + [20.0], "EMA200": 90.0})
    assert vb.find_breakouts(df.iloc[1:]) == {}
    older = pd.DataFrame({"close": [200.0], "high": [200.0], "volume": [0.0], "EMA200": [90.0]})     # 21일 전은 안 본다
    longer = pd.concat([older, df], ignore_index=True)
    assert vb.find_breakouts(longer) == reference(longer) == {21: 2.0}


def test_signal_text_and_blocking():
    df = pd.DataFrame({"close": [95.0] * 20 + [101.0], "high": 100.0, "volume": [10.0] * 20 + [35.0], "EMA200": 90.0})
    signals = vb.compute_breakout_signals(df)
    assert signals == {20: [Signal("거래량 돌파 · 평소의 3.5배", "long")]}
    for level, counted in ((2, True), (3, False)):       # 위험이면 세고 금지면 뺀다
        risk = {"long": trend_risk.Risk(level, ("역배열", "장대음봉", "지지 붕괴")[:level])}
        ((signal, side),) = trend_risk.apply_risk(signals[20], risk)
        assert (signal.direction, side) == ("long" if counted else "reference", "long")


# --- 미래 참조 없음
def test_no_future_reference(extended_daily_data):
    full = vb.find_breakouts(ma_regime.compute_ma_regime(extended_daily_data))
    for cut in sorted({cut for i in full for cut in (i, i + 1)}):
        assert vb.find_breakouts(ma_regime.compute_ma_regime(extended_daily_data.iloc[:cut])) == {i: r for i, r in full.items() if i < cut}


# --- 사용자와 확인한 정답
ANSWERS = """
    2023-01-14 2023-03-14 2023-03-17 2023-06-20 2023-06-21 2023-10-23 2023-11-09 2023-12-04 2023-12-05
    2024-01-02 2024-01-08 2024-02-09 2024-02-12 2024-02-14 2024-02-27 2024-02-28 2024-03-04 2024-05-20 2024-10-15 2024-10-29
    2024-11-06 2024-11-10 2024-11-11 2024-11-13
    2025-01-17 2025-04-22 2025-05-08 2025-05-21 2025-05-22 2025-07-10 2025-07-11 2025-07-14 2025-08-13 2025-10-01 2025-10-02 2025-10-03
    2026-08-20 2026-08-21 2026-09-21
""".split()


def shown(response, prefix="거래량 돌파"):
    return {date: s for date, day in response["signals"].items() for s in day if s["text"].startswith(prefix)}


def counts(response):
    day = [s["direction"] for signals in response["signals"].values() for s in signals]
    return *(day.count(d) for d in ("long", "short", "reference")), len(response["signals"])


def runs(response):
    found = response["long_runs"]
    return len(found), dict(Counter(run["status"] for run in found)), sum(len(run["sells"]) for run in found)


def test_answers(frozen_response, extended_response):
    signals = shown(frozen_response)
    assert list(signals) == ANSWERS and len(ANSWERS) == 39
    assert {(s["direction"], s["invalidation"]) for s in signals.values()} == {("long", None)}
    assert [s["text"].split(" · ")[1] for date, s in signals.items() if date >= "2026"] == ["평소의 3.0배", "평소의 3.5배", "평소의 2.2배"]
    assert list(shown(extended_response)) == ANSWERS                                  # 10/28 이후에는 새로 나오는 날이 없다
    assert not set(signals) & set(shown(frozen_response, "RSI2"))
    assert counts(frozen_response) == (412, 427, 170, 751)


def test_long_runs_with_the_new_longs(frozen_response, extended_response):
    """진행선의 규칙은 그대로이고 롱 개수가 늘어서 결과만 바뀐다."""
    assert runs(frozen_response) == (78, {"done": 62, "stopped": 15, "open": 1}, 208)
    assert runs(extended_response) == (83, {"done": 65, "stopped": 17, "open": 1}, 216)


@pytest.mark.parametrize(("rsi2", "expected"), [(True, (373, 427, 170, 725)), (False, (329, 427, 170, 706))])
def test_switched_off_is_the_same_as_before(monkeypatch, frozen_response, rsi2, expected):
    monkeypatch.setattr(feature_flags, "ENABLE_VOLUME_BREAKOUT", False)
    monkeypatch.setattr(feature_flags, "ENABLE_RSI2_DIP", rsi2)
    off = golden_support.daily_response()
    assert counts(off) == expected
    changed = {"signals", "long_runs"} if rsi2 else {"signals", "long_runs", "rsi2_end_by_date"}
    assert {key for key in off if off[key] != frozen_response[key]} == changed
    gone = ("거래량 돌파",) if rsi2 else ("거래량 돌파", "RSI2")
    kept = {date: rest for date, day in frozen_response["signals"].items() if (rest := [s for s in day if not s["text"].startswith(gone)])}
    assert off["signals"] == kept


def test_only_volume_breakouts(monkeypatch):
    monkeypatch.setattr(feature_flags, "ENABLE_RSI2_DIP", False)
    assert counts(golden_support.daily_response()) == (368, 427, 170, 732)
