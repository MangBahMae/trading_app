"""급락 저점 재방문(crash_retest.py) - docs/signal-redesign-spec.md 2-5c."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import crash_retest as cr  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
from candle_patterns import compute_candle_shape  # noqa: E402


def crash_low_retests(open_, high, low, close, shape):
    """사용자와 확정한 기준 코드 그대로 - 고치지 않는다. [(신호 행, 급락 저점 행)]"""
    out, ref = [], None
    for i in range(20, len(close)):
        if ref is not None and 4 <= i - ref <= 75:
            zone_top = min(open_[ref], close[ref])
            if low[i] <= zone_top and close[i] >= low[ref] and (close[i] > open_[i] or shape[i]):
                out.append((i, ref))
        if low[i] <= min(low[i-20:i+1]) and low[i] / max(high[i-20:i+1]) - 1 <= -0.20:
            ref = i                       # 오늘 판정이 끝난 뒤에 바꾼다
    return out


def reference(df):
    columns = [df[col].tolist() for col in ("open", "high", "low", "close")]
    return crash_low_retests(*columns, compute_candle_shape(df)["shape"].tolist())


# --- 기준 코드와 같은 결과
def test_matches_the_reference_code_on_real_candles(extended_daily_data, frozen_weekly_data):
    for df in (extended_daily_data, frozen_weekly_data):
        assert list(cr.find_crash_retests(df).items()) == reference(df) != []


@pytest.mark.parametrize("seed", range(6))
def test_matches_the_reference_code_on_random_candles(seed):
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(rng.normal(0, 0.05, 800)))
    open_ = np.append(1000, close[:-1])
    df = pd.DataFrame({
        "open": open_, "high": np.maximum(open_, close) * (1 + rng.uniform(0, 0.03, 800)),
        "low": np.minimum(open_, close) * (1 - rng.uniform(0, 0.03, 800)), "close": close, "volume": rng.uniform(1, 9, 800),
    })
    assert list(cr.find_crash_retests(df).items()) == reference(df) != []


# --- 경계값. 급락 저점 캔들은 저점 80, 저점 구간 80~82
FLAT = (100, 101, 99, 100)
CRASH = (95, 96, 80, 82)
AWAY = (90, 91, 88, 90.8)     # 저점 구간에 안 닿는 날
RETEST = (84, 87, 81, 86)     # 저점 구간에 닿은 양봉(모양 없음)


def run(rows):
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float).assign(volume=1.0)
    return cr.find_crash_retests(df)


def retest_after(bars, today=RETEST, crash=CRASH, flat=20):
    """급락 저점에서 bars봉 뒤가 today일 때 그날 신호가 있는지."""
    found = run([FLAT] * flat + [crash] + [AWAY] * (bars - 1) + [today])
    assert found in ({}, {flat + bars: flat})
    return bool(found)


def test_constants():
    assert (cr.CRASH_LOOKBACK, cr.CRASH_MIN_DROP, cr.RETEST_MIN_BARS, cr.RETEST_MAX_BARS) == (20, 0.20, 4, 75)


@pytest.mark.parametrize(("bars", "hit"), [(3, False), (4, True), (75, True), (76, False)])
def test_bars_since_the_crash_low(bars, hit):
    assert retest_after(bars) is hit


@pytest.mark.parametrize(("today", "hit"), [
    ((84, 87, 82, 86), True),        # 저가가 구간 위쪽 끝과 같다
    ((84, 87, 82.01, 86), False),
    ((79, 81.5, 78.5, 80), True),    # 장중에 저점보다 내려갔지만 종가가 저점과 같다
    ((79, 81.5, 78.5, 79.99), False),
    ((86, 87, 81, 84), False),       # 음봉
    ((86, 87, 81, 85.9), True),      # 음봉이지만 망치형
])
def test_conditions_of_the_retest_day(today, hit):
    assert retest_after(10, today) is hit


@pytest.mark.parametrize(("low", "hit"), [(80.79, True), (80.81, False)])   # 최고가 101에서 20% = 80.8
def test_drop_needed_for_a_crash_low(low, hit):
    assert retest_after(10, crash=(95, 96, low, 82)) is hit


def test_crash_low_needs_twenty_earlier_candles_and_the_lowest_low():
    assert not retest_after(10, flat=19)
    lower_before = [FLAT] * 19 + [(95, 96, 79.9, 95)]                       # 20% 넘게 빠졌지만 이 날도 급락 저점이 될 앞쪽 봉이 모자라다
    assert run(lower_before + [CRASH] + [AWAY] * 9 + [RETEST]) == {}        # 다음 날 저가 80은 최저가가 아니다


def test_a_new_crash_low_is_used_from_the_next_day():
    new_low = (84, 87, 79, 86)       # 앞 저점의 재방문이면서 자기도 새 급락 저점. 저점 구간 79~84
    rows = [FLAT] * 20 + [CRASH] + [AWAY] * 5 + [new_low] + [AWAY] * 3 + [(84.5, 87, 83.5, 86)] * 2
    assert run(rows) == {26: 20, 30: 26, 31: 26}     # 앞 저점(80~82)이었다면 저가 83.5는 닿지 않는다. 닿을 때마다 낸다


# --- 사용자와 확인한 정답
def shown(response, direction):
    """{날짜: 문구} - 그 방향으로 내려간 급락 저점 재방문."""
    return {date: s["text"] for date, day in response["signals"].items() for s in day
            if s["text"].startswith(cr.SIGNAL_TEXT) and s["direction"] == direction}


def test_frozen_daily_answers(frozen_response):
    counted, blocked = shown(frozen_response, "long"), shown(frozen_response, "reference")
    assert len(counted) + len(blocked) == 30 and len(counted) == 25
    assert list(blocked) == ["2024-07-05", "2024-09-07", "2024-09-08", "2025-04-07", "2026-01-30"]
    assert all(text.endswith(" - 롱 금지 (역배열·장대음봉·지지 붕괴)") for text in blocked.values())
    assert {d: text for d, text in counted.items() if d >= "2026"} == dict.fromkeys(
        ["2026-06-10", "2026-06-26", "2026-06-27", "2026-06-29", "2026-07-01", "2026-07-02"], "급락 저점 재방문 · 저점 59,131")


def test_answers_after_the_frozen_daily_data(extended_response):
    assert {d: text for d, text in shown(extended_response, "long").items() if d > "2026-10-28"} == {
        **dict.fromkeys(["2026-11-25", "2026-11-29", "2026-11-30"], "급락 저점 재방문 · 저점 55,130"),
        "2026-12-16": "급락 저점 재방문 · 저점 40,833"}
    assert extended_response["risk_by_date"]["2026-12-16"]["long"]["stage"] == "위험"     # 위험이어도 센다


def test_other_longs_of_the_same_day_are_kept(frozen_response):
    both = [d for d in shown(frozen_response, "long") if any(s["text"].startswith("투매 소진") for s in frozen_response["signals"][d])]
    assert both == ["2022-05-24", "2025-03-04"]


# --- 차트의 저점 구간 띠
def test_band_only_on_counted_days(frozen_response):
    bands = frozen_response["crash_low_by_date"]
    assert list(bands) == list(shown(frozen_response, "long"))
    candles = {c["date"]: c for c in frozen_response["candles"]}
    crash = candles["2026-06-05"]
    assert bands["2026-06-10"] == {"date": "2026-06-05", "low": 59130.91, "top": min(crash["open"], crash["close"])}
    assert all(band["low"] < band["top"] and candles[band["date"]]["low"] == band["low"] for band in bands.values())


# --- 미래 참조 없음
def test_no_future_reference(frozen_daily_data):
    full = cr.find_crash_retests(frozen_daily_data)
    for cut in sorted({cut for i, crash in full.items() for cut in (i, i + 1, crash + 1)}):     # 신호 전날까지, 그날까지, 저점 날까지
        assert cr.find_crash_retests(frozen_daily_data.iloc[:cut]) == {i: crash for i, crash in full.items() if i < cut}


# --- API
def test_api_daily_only(seed_snapshot_db, weekly_offline):
    from app.main import app
    client = TestClient(app)
    body = client.get("/api/dashboard?refresh=true").json()
    assert len(body["crash_low_by_date"]) == 25 and set(body["crash_low_by_date"]["2026-06-10"]) == {"date", "low", "top"}
    weekly = client.get("/api/dashboard/weekly").json()
    assert weekly["signals"] and "crash_low_by_date" not in weekly
