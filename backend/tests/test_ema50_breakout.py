"""EMA50 돌파는 3일 버텨야 인정(ema50_breakout.py) - docs/signal-redesign-spec.md 2-1b."""
import numpy as np
import pandas as pd
import pytest

import ema50_breakout as eb  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import feature_flags
import golden_support
import ma_regime
import sr_touch

FIRST = "EMA50 위로 마감 · 3일 버티면 돌파"
BREAKOUT = "EMA50 돌파 · 3일 연속 위에서 마감"
FAILED = "EMA50 돌파 실패"


def ema50_breakouts(close, ema20, ema50):
    """사용자와 확정한 기준 코드 그대로 - 고치지 않는다. {행: (이름, 간격%)}. 그날 마감까지의 값만 쓴다. EMA50이 아직 없는 날은 nan."""
    out, side, start, gap = {}, None, None, None
    for i in range(len(close)):
        if ema50[i] != ema50[i]:
            side = start = None
            continue
        prev = side
        if close[i] > ema50[i]:
            side = "위"
        elif close[i] < ema50[i]:
            side = "아래"                          # 같으면 전날 쪽 그대로
        if prev == "아래" and side == "위":
            start = i
            gap = (ema50[i-1] / ema20[i-1] - 1) * 100      # 넘기 전날. +면 EMA20이 EMA50보다 아래
            out[i] = ("첫날" if gap <= 3 else "첫날(벌어짐)", gap)
        elif prev == "위" and side == "아래":
            if start is not None and i - start <= 2:
                out[i] = ("실패", gap)
            start = None
        elif start is not None and i - start == 2 and gap <= 3:
            out[i] = ("돌파", gap)
    return out


def reference(df):
    names = {"첫날": eb.FIRST_DAY, "첫날(벌어짐)": eb.FIRST_DAY, "돌파": eb.BREAKOUT, "실패": eb.FAILED}
    found = ema50_breakouts(*(df[col].tolist() for col in ("close", "EMA20", "EMA50")))
    assert all((name == "첫날(벌어짐)") == (gap > 3) for name, gap in found.values() if name.startswith("첫날"))
    return {i: (names[name], gap) for i, (name, gap) in found.items()}


# --- 기준 코드와 같은 결과
def test_matches_the_reference_code_on_real_candles(extended_daily_data):
    df = ma_regime.compute_ma_regime(extended_daily_data)
    assert eb.find_breakouts(df) == reference(df) != {}


@pytest.mark.parametrize("seed", range(6))
def test_matches_the_reference_code_on_random_candles(seed):
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(rng.normal(0, 0.03, 1500)))
    df = ma_regime.compute_ma_regime(pd.DataFrame({
        "open_time": pd.date_range("2020-01-01", periods=1500, tz="UTC"), "open": close, "high": close * 1.01, "low": close * 0.99,
        "close": close, "volume": 1.0}))
    found = eb.find_breakouts(df)
    assert found == reference(df)
    assert {event.kind for event in found.values()} == {eb.FIRST_DAY, eb.BREAKOUT, eb.FAILED}
    assert {event.gap <= eb.GAP_MAX_PCT for event in found.values()} == {True, False}


# --- 경계값. EMA50은 늘 100이고 고가/저가는 종가에서 1씩이라, 종가가 101 이하 99 이상일 때만 EMA50에 닿는다
def frame(closes, ema20=98.0):
    close = pd.Series(closes, dtype=float)
    return pd.DataFrame({"close": close, "high": close + 1, "low": close - 1, "EMA20": ema20, "EMA50": 100.0, "EMA200": np.nan})


def texts(closes, ema20=98.0):
    df = frame(closes, ema20)
    assert eb.find_breakouts(df) == reference(df)
    out = eb.apply_breakouts(df, sr_touch.compute_ema_side_signals(df))
    assert all(len(day) <= 1 for day in out.values())      # EMA50 신호는 하루 최대 1개
    return [(out[i][0].text, out[i][0].direction) if out[i] else None for i in range(len(df))]


def test_constants():
    assert (eb.HOLD_DAYS, eb.GAP_MAX_PCT) == (3, 3.0)
    assert feature_flags.ENABLE_EMA50_BREAKOUT_HOLD is True


def test_counted_on_the_third_day_above():
    assert texts([95, 105, 105, 105, 105]) == [None, (FIRST, "reference"), None, (BREAKOUT, "long"), None]


def test_breakout_replaces_the_support_of_the_same_day():
    touch = 100.5
    assert texts([95, touch, touch, touch, touch]) == [
        None, (FIRST, "reference"), ("EMA50 지지", "long"), (BREAKOUT, "long"), ("EMA50 지지", "long")]


@pytest.mark.parametrize(("closes", "last"), [
    ([95, 105, 95], FAILED),                                 # 2일째 실패
    ([95, 105, 105, 95], FAILED),                            # 3일째 실패
    ([95, 105, 105, 105, 95], "EMA50 하향 이탈"),            # 4일째는 그냥 이탈
])
def test_falling_back_below(closes, last):
    shown = texts(closes)
    assert shown[-1] == (last, "short") and [i for i, s in enumerate(shown) if s and s[0] == BREAKOUT] == ([3] if len(closes) == 5 else [])


def test_nothing_more_after_a_failure_while_below():
    assert texts([95, 105, 95, 95, 95])[2:] == [(FAILED, "short"), None, None]      # 넘은 날부터 3일째여도 돌파가 아니다


def test_a_new_cross_starts_over_after_a_failure():
    assert texts([95, 105, 95, 105, 105, 105]) == [
        None, (FIRST, "reference"), (FAILED, "short"), (FIRST, "reference"), None, (BREAKOUT, "long")]


def test_wide_gap_never_becomes_a_breakout_but_can_fail():
    first = ("EMA50 위로 마감 · 이평선 5.0% 벌어짐", "reference")
    assert texts([95, 105, 105, 105, 105], ema20=100 / 1.05) == [None, first, None, None, None]
    assert texts([95, 105, 105, 95], ema20=100 / 1.05) == [None, first, None, (FAILED, "short")]
    assert texts([95, 100.5, 100.5, 100.5], ema20=100 / 1.05)[2:] == [("EMA50 지지", "long")] * 2      # 돌파가 아니면 지지는 그대로


@pytest.mark.parametrize(("ema20", "narrow"), [
    (100 / 1.0299, True), (100 / 1.0301, False),
    (110, True),       # EMA20이 EMA50보다 위
])
def test_three_percent_gap(ema20, narrow):
    shown = texts([95, 105, 105, 105], ema20)
    assert (shown[1][0] == FIRST, shown[3] == (BREAKOUT, "long")) == (narrow, narrow)


def test_exactly_three_percent_gap_follows_the_reference_code():
    """103 / 100 - 1은 소수 계산 오차로 3%를 아주 조금 넘어 '벌어짐'이 된다. 기준 코드도 같다."""
    df = frame([95, 110, 110, 110], 100.0).assign(EMA50=103.0)
    assert [(i, e.kind) for i, e in eb.find_breakouts(df).items()] == [(1, eb.FIRST_DAY)]
    assert eb.find_breakouts(df) == reference(df)
    assert eb.apply_breakouts(df, sr_touch.compute_ema_side_signals(df))[1][0].text == "EMA50 위로 마감 · 이평선 3.0% 벌어짐"


def test_gap_is_measured_on_the_day_before_the_cross():
    wide, near = 100 / 1.05, 98.0
    assert texts([95, 105, 105, 105], [near, wide, wide, wide])[1][0] == FIRST
    assert texts([95, 105, 105, 105], [wide, near, near, near])[1][0] == "EMA50 위로 마감 · 이평선 5.0% 벌어짐"


def test_a_close_equal_to_the_ema_stays_on_the_previous_side():
    assert texts([95, 100, 105, 100, 105])[1:] == [("EMA50 저항", "short"), (FIRST, "reference"), ("EMA50 지지", "long"), (BREAKOUT, "long")]


def test_unknown_side_at_the_start_is_not_a_cross():
    assert texts([105, 105, 105, 95])[-1] == ("EMA50 하향 이탈", "short")


def test_other_signals_and_the_input_are_untouched():
    df = frame([95, 105, 105, 105, 95]).assign(EMA200=[90, 90, 90, 104.5, 90])
    before = sr_touch.compute_ema_side_signals(df)
    kept = {i: list(day) for i, day in before.items()}
    out = eb.apply_breakouts(df, before)
    assert before == kept
    ema200 = lambda signals: {i: [s for s in day if s.text.startswith("EMA200")] for i, day in signals.items()}  # noqa: E731
    assert ema200(out) == ema200(before) and any(ema200(before).values())


# --- 사용자와 확인한 정답
def by_text(response, prefix):
    return {date: s for date, day in response["signals"].items() for s in day if s["text"].startswith(prefix)}


BREAKOUT_DAYS = """2022-03-18 2022-08-12 2022-10-27 2023-01-10 2023-03-15 2023-05-30 2023-06-21 2023-08-10 2023-09-30 2023-10-17
2024-01-17 2024-01-28 2024-04-22 2024-05-17 2024-08-25 2024-09-19 2024-10-06 2024-10-13 2025-01-02 2025-01-12 2025-04-23
2025-06-25 2025-08-05 2025-09-12 2025-10-01 2026-01-15 2026-04-09 2026-07-22 2026-08-09 2026-08-19""".split()
WIDE_DAYS = ["2022-02-28", "2022-07-28", "2022-09-10", "2022-10-04", "2022-12-13", "2024-07-15", "2026-03-15"]
REPLACED_SUPPORT_DAYS = ["2022-03-18", "2023-08-10", "2023-09-30", "2024-01-28", "2024-04-22", "2025-01-12", "2025-08-05",
                         "2026-04-09", "2026-08-19"]


def test_frozen_daily_answers(frozen_response):
    first, wide = by_text(frozen_response, FIRST), by_text(frozen_response, "EMA50 위로 마감 · 이평선")
    assert (len(first), list(wide)) == (49, WIDE_DAYS)
    assert {(s["direction"], s["risk"]) for s in [*first.values(), *wide.values()]} == {("reference", None)}
    assert wide["2026-03-15"]["text"] == "EMA50 위로 마감 · 이평선 5.0% 벌어짐"
    breakouts, failed = by_text(frozen_response, BREAKOUT), by_text(frozen_response, FAILED)
    assert list(breakouts) == BREAKOUT_DAYS and {s["direction"] for s in breakouts.values()} == {"long"}
    assert len(failed) == 20 and {s["direction"] for s in failed.values()} == {"short"}
    assert len(by_text(frozen_response, "EMA50 하향 이탈")) == 35 and not by_text(frozen_response, "EMA50 상향 돌파")
    assert all(s["invalidation"] is None for s in [*breakouts.values(), *failed.values()])


def test_answers_after_the_frozen_daily_data(extended_response):
    later = {(d, s["text"]) for d, s in by_text(extended_response, "EMA50 ").items() if d > "2026-10-28"}
    mine = {(d, text) for d, text in later if text.startswith(("EMA50 위로", "EMA50 돌파"))}
    assert mine == {("2026-10-29", FAILED), ("2026-11-04", FIRST), ("2026-11-05", FAILED)}


def test_switched_off_is_the_old_rule_and_only_ema50_signals_differ(monkeypatch, frozen_response):
    monkeypatch.setattr(feature_flags, "ENABLE_EMA50_BREAKOUT_HOLD", False)
    off = golden_support.daily_response()
    assert {key for key in off if off[key] != frozen_response[key]} == {"signals", "long_runs"}      # 위험 단계, 무효선, 나머지 차트 항목은 그대로(롱 진행선은 신호 개수로 만든다)
    kinds = {k: len(by_text(off, f"EMA50 {k}")) for k in ("지지", "저항", "상향 돌파", "하향 이탈", "위로 마감", "돌파")}
    on = {k: len(by_text(frozen_response, f"EMA50 {k}")) for k in kinds}
    assert kinds == {"지지": 72, "저항": on["저항"], "상향 돌파": 56, "하향 이탈": 55, "위로 마감": 0, "돌파": 0}
    assert [d for d in by_text(off, "EMA50 지지") if d not in by_text(frozen_response, "EMA50 지지")] == REPLACED_SUPPORT_DAYS

    def others(response):
        return {d: rest for d, day in response["signals"].items() if (rest := [s for s in day if not s["text"].startswith("EMA50 ")])}
    assert others(off) == others(frozen_response)


# --- 미래 참조 없음
def test_no_future_reference(extended_daily_data):
    df = ma_regime.compute_ma_regime(extended_daily_data)
    full = eb.find_breakouts(df)
    for cut in sorted({cut for i in full for cut in (i, i + 1)}):
        assert eb.find_breakouts(df.iloc[:cut]) == {i: event for i, event in full.items() if i < cut}
