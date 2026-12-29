"""EMA20 첫 접촉 숏(ema20_first_touch.py) - docs/signal-redesign-spec.md 2-1c."""
import numpy as np
import pandas as pd
import pytest

import ema20_first_touch as et  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import feature_flags
import golden_support
import ma_regime
import trend_risk
from signal_types import Signal


def ema20_first_touches(high, close, ema20, ema50):
    """사용자와 확정한 기준 코드 그대로 - 고치지 않는다. {행: 간격%}. 역배열 쪽으로 벌어진 하락에서 EMA20에 처음 닿은 날."""
    out, away, used = {}, 0, True      # away: EMA20에 안 닿고 아래에 있던 연속 일수. 데이터 시작 직후는 첫 접촉인지 몰라 쓴 것으로 둔다
    for i in range(1, len(close)):
        if ema50[i-1] != ema50[i-1]:
            continue
        if ema20[i] >= ema50[i]:
            used = False                           # EMA20이 EMA50 위로 올라온 적이 있어야 다시 "첫 접촉"
        touched = high[i] >= ema20[i]
        if touched and away >= 5 and ema20[i-1] < ema50[i-1]:
            gap = (ema50[i-1] / ema20[i-1] - 1) * 100
            if not used and gap >= 3:
                out[i] = gap
            used = True                            # 간격이 3%보다 좁아도 첫 접촉은 쓴 것으로 본다
        away = 0 if touched else away + 1
    return out


def reference(df):
    return ema20_first_touches(*(df[col].tolist() for col in ("high", "close", "EMA20", "EMA50")))


# --- 기준 코드와 같은 결과
def test_matches_the_reference_code_on_real_candles(extended_daily_data):
    df = ma_regime.compute_ma_regime(extended_daily_data)
    assert et.find_first_touches(df) == reference(df) != {}


def test_matches_the_reference_code_on_random_candles():
    total = 0
    for seed in range(8):
        rng = np.random.default_rng(seed)
        close = 1000 * np.exp(np.cumsum(rng.normal(-0.001, 0.03, 1500)))
        df = ma_regime.compute_ma_regime(pd.DataFrame({
            "open_time": pd.date_range("2020-01-01", periods=1500, tz="UTC"), "open": close, "high": close * 1.01, "low": close * 0.99,
            "close": close, "volume": 1.0}))
        found = et.find_first_touches(df)
        assert found == reference(df)
        total += len(found)
    assert total >= 8


# --- 경계값. EMA20은 95, EMA50은 100(간격 5.3%)
ABOVE = (101, 101)            # (고가, EMA20): EMA20이 EMA50 위 - 첫 접촉을 다시 셀 수 있게 된다
AWAY, TOUCH = (94, 95), (95, 95)


def run(rows, ema50=100.0):
    df = pd.DataFrame(rows, columns=["high", "EMA20"], dtype=float).assign(EMA50=ema50)
    df["close"] = df["high"] - 1
    found = et.find_first_touches(df)
    assert found == reference(df)
    return list(found)


START = [ABOVE] * 2


def test_constants():
    assert (et.GAP_MIN_PCT, et.MIN_DAYS_AWAY) == (3.0, 5)
    assert feature_flags.ENABLE_EMA20_FIRST_TOUCH is True


@pytest.mark.parametrize(("days", "hit"), [(4, False), (5, True), (6, True)])
def test_days_away_before_the_touch(days, hit):
    assert run(START + [AWAY] * days + [TOUCH]) == ([2 + days] if hit else [])


def test_the_high_must_reach_the_ema_and_the_close_does_not_matter():
    assert run(START + [AWAY] * 5 + [(94.99, 95)]) == []
    df = pd.DataFrame(START + [AWAY] * 5 + [(97, 95)], columns=["high", "EMA20"], dtype=float).assign(EMA50=100.0)
    for close in (90.0, 96.5):
        assert list(et.find_first_touches(df.assign(close=close))) == list(reference(df.assign(close=close))) == [7]


def test_only_the_first_touch_until_the_ema20_comes_back_above_the_ema50():
    fall = [AWAY] * 5 + [TOUCH]
    assert run(START + fall + fall) == [7]
    assert run(START + fall + [ABOVE] + fall) == [7, 14]
    assert run(START + fall + [(100, 100)] + fall) == [7, 14]        # EMA20이 EMA50과 같아도 올라온 것이다
    assert run(START + fall + [(99.9, 99.9)] + fall) == [7]


def test_a_touch_too_soon_does_not_use_up_the_first_touch():
    """4일 만에 닿은 날은 첫 접촉 판정 대상이 아니라서, 그 뒤 5일 떨어졌다 닿으면 첫 접촉이다(기준 코드)."""
    assert run(START + [AWAY] * 4 + [TOUCH] + [AWAY] * 5 + [TOUCH]) == [12]


@pytest.mark.parametrize(("ema50", "hit"), [(103, True), (102.99, False), (103.01, True)])       # EMA20 100에서 정확히 3% = 103
def test_three_percent_gap(ema50, hit):
    assert run([(104, 104)] * 2 + [(99, 100)] * 5 + [(100, 100)], ema50) == ([7] if hit else [])


def test_a_touch_with_a_narrow_gap_uses_up_the_first_touch():
    narrow = [(97, 98)] * 5 + [(98, 98)]       # 간격 2.0%
    assert run(START + narrow + [AWAY] * 5 + [TOUCH]) == []


def test_a_touch_while_the_ema20_was_still_above_does_not_use_up_the_first_touch():
    above_and_away = [(100, 101)] * 6        # 어제 EMA20이 EMA50 위였던 날의 접촉은 첫 접촉 판정 대상이 아니다
    assert run(above_and_away + [TOUCH] + [AWAY] * 5 + [TOUCH]) == [12]


def test_gap_is_measured_on_the_day_before_the_touch():
    assert run(START + [AWAY] * 4 + [(94, 98), (95, 95)]) == []
    assert run(START + [AWAY] * 5 + [(98, 98)]) == [7]


def test_unknown_first_touch_at_the_start_of_the_data():
    assert run([AWAY] * 8 + [TOUCH]) == []                                    # 앞에서 이미 닿았는지 모른다
    assert run([ABOVE] * 2 + [AWAY] * 5 + [TOUCH], [np.nan] * 3 + [100.0] * 5) == []       # EMA50이 생긴 뒤부터만 본다


def test_signal_text_and_blocking():
    df = pd.DataFrame(START + [AWAY] * 5 + [TOUCH], columns=["high", "EMA20"], dtype=float).assign(EMA50=100.0)
    assert et.compute_first_touch_signals(df) == {7: [Signal("EMA20 첫 접촉 · 이평선 5.3% 벌어짐", "short")]}
    for level, counted in ((2, True), (3, False)):       # 위험이면 세고 금지면 뺀다
        risk = {"short": trend_risk.Risk(level, ("정배열", "장대양봉", "저항 돌파")[:level])}
        ((signal, side),) = trend_risk.apply_risk(et.compute_first_touch_signals(df)[7], risk)
        assert (signal.direction, side) == ("short" if counted else "reference", "short")


# --- 사용자와 확인한 정답
def shown(response):
    return {date: s for date, day in response["signals"].items() for s in day if s["text"].startswith("EMA20 ")}


def test_frozen_daily_answers(frozen_response, extended_response):
    signals = shown(frozen_response)
    assert list(signals) == ["2022-09-09", "2022-11-30", "2023-08-29", "2026-06-15"]
    assert {(s["direction"], s["invalidation"]) for s in signals.values()} == {("short", None)}
    assert signals["2026-06-15"]["text"] == "EMA20 첫 접촉 · 이평선 6.2% 벌어짐"
    assert sum(s["direction"] == "short" for s in frozen_response["signals"]["2026-06-15"]) == 2
    texts = lambda found: {date: (s["text"], s["direction"]) for date, s in found.items()}  # noqa: E731
    assert texts(shown(extended_response)) == texts(signals)       # 10/28 이후에는 새로 나오는 날이 없다


def counts(response):
    return tuple(sum(s["direction"] == d for day in response["signals"].values() for s in day) for d in ("long", "short", "reference"))


@pytest.mark.parametrize(("breakout_hold", "first_touch", "expected"), [
    (True, True, (329, 427, 166)), (True, False, (329, 423, 166)), (False, True, (364, 427, 110)), (False, False, (364, 423, 110)),
])
def test_two_switches_are_independent(monkeypatch, frozen_response, breakout_hold, first_touch, expected):
    monkeypatch.setattr(feature_flags, "ENABLE_EMA50_BREAKOUT_HOLD", breakout_hold)
    monkeypatch.setattr(feature_flags, "ENABLE_EMA20_FIRST_TOUCH", first_touch)
    monkeypatch.setattr(feature_flags, "ENABLE_FLOOR_CANDLE", False)      # 바닥 도지(참고 4개)는 따로 센다(test_floor_candle.py)
    monkeypatch.setattr(feature_flags, "ENABLE_RSI2_DIP", False)          # RSI2 눌림(롱 44개)도 따로 센다(test_rsi2_dip.py)
    monkeypatch.setattr(feature_flags, "ENABLE_VOLUME_BREAKOUT", False)   # 거래량 돌파(롱 39개)도 따로 센다(test_volume_breakout.py)
    response = golden_support.daily_response()
    assert counts(response) == expected and bool(shown(response)) is first_touch
    assert all(response[key] == frozen_response[key] for key in response if key not in ("signals", "long_runs", "rsi2_end_by_date"))   # 롱 진행선은 신호 개수로 만든다


# --- 미래 참조 없음
def test_no_future_reference(extended_daily_data):
    df = ma_regime.compute_ma_regime(extended_daily_data)
    full = et.find_first_touches(df)
    for cut in sorted({cut for i in full for cut in (i, i + 1)} | set(range(1, len(df), 25))):
        assert et.find_first_touches(df.iloc[:cut]) == {i: gap for i, gap in full.items() if i < cut}
