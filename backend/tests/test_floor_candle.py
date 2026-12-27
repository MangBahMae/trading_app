"""급락 뒤 바닥 도지/망치형/역망치형(floor_candle.py) - docs/signal-redesign-spec.md 2-3b."""
import numpy as np
import pandas as pd
import pytest

import candle_patterns  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import crash_retest
import feature_flags
import floor_candle as fc
import golden_support
from signal_types import Signal


def floor_candles(open_, high, low, close, shapes):
    """사용자와 확정한 기준 코드 그대로 - 고치지 않는다. {행: 급락 저점 행}. shapes = compute_candle_shape의 모양(없으면 None). 그날 마감까지의 값만 쓴다."""
    out, crash = {}, None
    for i in range(20, len(close)):
        # 급락 저점(2-5c와 같은 기준). 오늘 새로 나왔으면 오늘부터 바꾸므로 그날은 신호가 없다
        if low[i] <= min(low[i-20:i+1]) and low[i] / max(high[i-20:i+1]) - 1 <= -0.20:
            crash = i
        if crash is None or not 4 <= i - crash <= 40 or shapes[i] is None:
            continue
        days = range(crash + 1, i + 1)          # 박스: 급락 저점 다음 날부터 오늘까지의 몸통
        top = max(max(open_[j], close[j]) for j in days)
        bottom = min(min(open_[j], close[j]) for j in days)
        if top > bottom and (close[i] - bottom) / (top - bottom) <= 0.25:
            out[i] = crash
    return out


def reference(df):
    shapes = candle_patterns.compute_candle_shape(df)["shape"].tolist()
    return floor_candles(*(df[col].tolist() for col in ("open", "high", "low", "close")), shapes)


# --- 기준 코드와 같은 결과
def test_matches_the_reference_code_on_real_candles(extended_daily_data):
    assert fc.find_floor_candles(extended_daily_data) == reference(extended_daily_data) != {}


def test_matches_the_reference_code_on_random_candles():
    total = 0
    for seed in range(8):
        rng = np.random.default_rng(seed)
        close = 1000 * np.exp(np.cumsum(rng.normal(-0.001, 0.04, 1200)))
        open_ = np.r_[close[0], close[:-1]] * 0.5 + close * 0.5
        wick = np.abs(rng.normal(0, 0.03, (2, 1200)))
        df = pd.DataFrame({
            "open": open_, "high": np.maximum(open_, close) * (1 + wick[0]), "low": np.minimum(open_, close) * (1 - wick[1]),
            "close": close, "volume": rng.uniform(1, 3, 1200)})
        found = fc.find_floor_candles(df)
        assert found == reference(df)
        total += len(found)
    assert total >= 20


# --- 경계값. (시가, 고가, 저가, 종가)
FLAT = (130, 131, 129, 130.8)         # 급락 전. 모양이 안 나오는 캔들
CRASH = (120, 121, 90, 95)            # 급락 저점: 131 -> 90
BOX = (100, 121, 99, 120)             # 박스 100~120을 만드는 양봉(모양 없음)
PLAIN = (110, 116, 109, 115)          # 모양 없음, 박스 안
DOJI = (102, 104, 100, 102)           # 종가 102 = 박스 아래쪽 10%
HAMMER = (102.5, 102.6, 97, 102)
INVERTED = (102, 107, 101.9, 102.5)


def frame(rows):
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
    return df.assign(open_time=pd.date_range("2024-01-01", periods=len(df), tz="UTC"), volume=1.0)


def after_crash(*rows):
    """급락 저점은 20행. rows는 그다음 날부터."""
    df = frame([FLAT] * 20 + [CRASH, *rows])
    found = fc.find_floor_candles(df)
    assert found == reference(df)
    return [i - 20 for i in found if found[i] == 20]


def test_constants():
    assert (fc.MIN_BARS, fc.MAX_BARS, fc.FLOOR_MAX_POSITION) == (4, 40, 0.25)
    assert feature_flags.ENABLE_FLOOR_CANDLE is True


@pytest.mark.parametrize(("day", "hit"), [(3, False), (4, True), (40, True), (41, False)])
def test_days_after_the_crash_low(day, hit):
    assert after_crash(BOX, *[PLAIN] * (day - 2), DOJI) == ([day] if hit else [])


@pytest.mark.parametrize(("close", "hit"), [(104.99, True), (105, True), (105.01, False)])      # 박스 100~120의 25% = 105
def test_close_must_be_in_the_lowest_quarter_of_the_box(close, hit):
    assert after_crash(BOX, PLAIN, PLAIN, (close, close + 2, close - 2, close)) == ([4] if hit else [])


def test_the_crash_candle_and_wicks_are_not_part_of_the_box():
    """급락 저점 캔들의 몸통(95~120)이나 꼬리를 넣으면 박스가 넓어져 105도 아래쪽 25%가 된다."""
    low_box = (100, 125, 99, 108)      # 몸통 100~108, 위꼬리 125
    assert after_crash(low_box, (104, 108, 103, 107), (104, 108, 103, 107), (103, 105, 101, 103)) == []
    assert after_crash(low_box, (104, 108, 103, 107), (104, 108, 103, 107), (102, 104, 100, 102)) == [4]


def test_today_is_part_of_the_box():
    assert after_crash(BOX, PLAIN, PLAIN, (99, 101, 97, 99)) == [4]          # 오늘이 박스의 새 바닥
    flat = [(100, 102, 98, 100)] * 3
    assert after_crash(*flat, (100, 101, 98, 99.9)) == [4]                   # 오늘 종가가 새 바닥을 만들어 박스가 생긴다
    small = [(100, 104.5, 99.5, 104)] * 3
    assert after_crash(*small, (105, 118, 91, 101.1)) == [4]                 # 오늘 시가까지 100~105: 22%
    assert after_crash(*small, (103.9, 117, 91, 101.1)) == []                # 100~104면 27.5%
    assert after_crash(*[(100, 100.9, 99.9, 100.8)] * 3, (110, 112, 108, 110)) == []


def test_only_doji_hammer_and_inverted_hammer():
    assert after_crash(BOX, PLAIN, PLAIN, (100, 105, 99, 104)) == []
    for candle in (DOJI, HAMMER, INVERTED):
        assert after_crash(BOX, PLAIN, PLAIN, candle) == [4]


def test_a_new_crash_low_today_has_no_signal_and_restarts_the_count():
    new_low = (92, 94, 89, 92)          # 도지이고 박스 바닥이지만 저가가 앞의 급락 저점보다 낮다
    df = frame([FLAT] * 20 + [CRASH, BOX, PLAIN, PLAIN, PLAIN, new_low, BOX, PLAIN, PLAIN, DOJI])
    assert crash_retest.is_crash_low(df["high"].tolist(), df["low"].tolist(), 25)
    assert fc.find_floor_candles(df) == reference(df) == {29: 25}
    assert after_crash(BOX, PLAIN, PLAIN, PLAIN, (92, 94, 90.5, 92)) == [5]      # 저점을 안 깨면 그대로 나온다


def test_box_without_height():
    """박스 높이가 0이면(모든 몸통이 같은 가격) 나누지 않고 신호도 없다."""
    assert after_crash(*[(100, 102, 98, 100)] * 6) == []


def test_no_crash_low_no_signal():
    df = frame([FLAT] * 20 + [(120, 121, 106, 110), BOX, PLAIN, PLAIN, DOJI])        # 131 -> 106은 19%
    assert fc.find_floor_candles(df) == reference(df) == {}


# --- 문구와 이미 있는 신호
def test_texts_and_skipping_days_that_already_have_a_candle_signal():
    for candle, text in ((DOJI, "바닥 도지"), (HAMMER, "바닥 망치형"), (INVERTED, "바닥 역망치형")):
        df = frame([FLAT] * 20 + [CRASH, BOX, PLAIN, PLAIN, candle])
        assert fc.compute_floor_candle_signals(df, {24: []}) == {24: [Signal(text, "reference")]}
        assert fc.compute_floor_candle_signals(df, {24: [Signal("7.0% 하락 뒤 도지", "long")]}) == {}
        assert text.startswith(fc.TEXT_PREFIX)


# --- 사용자와 확인한 정답
def floor_days(response):
    return {date: s["text"] for date, day in response["signals"].items() for s in day if s["text"].startswith("바닥 ")}


FROZEN = dict.fromkeys(("2022-07-03", "2025-03-31", "2025-12-18", "2026-06-27"), "바닥 도지")
LATER = {"2026-11-30": "바닥 도지", "2026-12-01": "바닥 도지", "2026-12-17": "바닥 역망치형"}
ALREADY_SHOWN = ["2022-03-12", "2022-07-02", "2025-03-30", "2025-04-07", "2026-06-26", "2026-12-16"]


def test_answers(frozen_response, extended_response, extended_daily_data):
    assert floor_days(frozen_response) == FROZEN
    assert floor_days(extended_response) == FROZEN | LATER
    dates = extended_daily_data["open_time"].dt.strftime("%Y-%m-%d").tolist()
    matched = [dates[i] for i in fc.find_floor_candles(extended_daily_data)]
    assert matched == sorted([*FROZEN, *LATER, *ALREADY_SHOWN])
    for date in ALREADY_SHOWN:
        assert [s for s in extended_response["signals"][date] if " 하락 뒤 " in s["text"]]
    for day in extended_response["signals"].values():
        for s in day:
            if s["text"].startswith("바닥 "):
                assert (s["direction"], s["risk"], s["invalidation"]) == ("reference", None, None)


def test_switched_off_only_removes_the_new_texts(monkeypatch, frozen_response):
    monkeypatch.setattr(feature_flags, "ENABLE_FLOOR_CANDLE", False)
    off = golden_support.daily_response()
    assert {key for key in off if off[key] != frozen_response[key]} == {"signals"}
    kept = {date: rest for date, day in frozen_response["signals"].items()
            if (rest := [s for s in day if not s["text"].startswith("바닥 ")])}
    assert off["signals"] == kept and not floor_days(off)

    def count(response):
        return tuple(sum(s["direction"] == d for day in response["signals"].values() for s in day) for d in ("long", "short", "reference"))
    assert (count(off), count(frozen_response)) == ((329, 427, 166), (329, 427, 170))


# --- 미래 참조 없음
def test_no_future_reference(extended_daily_data):
    full = fc.find_floor_candles(extended_daily_data)
    for cut in sorted({cut for i in full for cut in (i, i + 1)} | set(range(1, len(extended_daily_data), 100))):
        assert fc.find_floor_candles(extended_daily_data.iloc[:cut]) == {i: crash for i, crash in full.items() if i < cut}
