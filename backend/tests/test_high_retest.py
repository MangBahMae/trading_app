"""직전 고점 재방문(high_retest.py) - docs/signal-redesign-spec.md 2-5e."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import golden_support
import high_retest as hr  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)


def high_retests(open_, high, low, close):
    """사용자와 확정한 기준 코드 그대로 - 고치지 않는다. [(신호 행, 직전 고점 행)]"""
    out, ref = [], None
    for i in range(20, len(close)):
        if ref is not None and 4 <= i - ref <= 75:
            zone_bottom = max(open_[ref], close[ref])
            pulled_back = min(low[ref+1:i]) <= high[ref] * 0.95
            if pulled_back and high[i] >= zone_bottom and close[i] <= high[ref] and close[i] < open_[i]:
                out.append((i, ref))
        if high[i] >= max(high[i-20:i+1]):
            ref = i                       # 오늘 판정이 끝난 뒤에 바꾼다
    return out


def reference(df):
    return high_retests(*(df[col].tolist() for col in ("open", "high", "low", "close")))


# --- 기준 코드와 같은 결과
def test_matches_the_reference_code_on_real_candles(extended_daily_data, frozen_weekly_data):
    for df in (extended_daily_data, frozen_weekly_data):
        assert list(hr.find_high_retests(df).items()) == reference(df) != []


@pytest.mark.parametrize("seed", range(6))
def test_matches_the_reference_code_on_random_candles(seed):
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(rng.normal(0, 0.03, 800)))
    open_ = np.append(1000, close[:-1])
    df = pd.DataFrame({
        "open": open_, "high": np.maximum(open_, close) * (1 + rng.uniform(0, 0.03, 800)),
        "low": np.minimum(open_, close) * (1 - rng.uniform(0, 0.03, 800)), "close": close,
    })
    assert list(hr.find_high_retests(df).items()) == reference(df) != []


# --- 경계값. 직전 고점 캔들은 고가 100, 고점 구간 97~100
FLAT = (90, 91, 89, 90)
PEAK = (91, 100, 90, 97)
RETEST = (97, 98, 95, 96)      # 고점 구간에 닿은 음봉


def away(days):
    """고점 구간에 안 닿고 5%보다 더 되밀린 날들. 고가가 날마다 낮아져서 21봉이 지나도 새 직전 고점이 안 생긴다."""
    return [tuple(price - day / 10 for price in (93, 94, 92, 93.5)) for day in range(days)]


def run(rows):
    return hr.find_high_retests(pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float))


def retest_after(bars, today=RETEST, between=None, flat=20):
    """직전 고점에서 bars봉 뒤가 today일 때 그날 신호가 있는지."""
    found = run([FLAT] * flat + [PEAK] + (between or away(bars - 1)) + [today])
    assert found in ({}, {flat + bars: flat})
    return bool(found)


def test_constants():
    assert (hr.HIGH_LOOKBACK, hr.MIN_PULLBACK, hr.RETEST_MIN_BARS, hr.RETEST_MAX_BARS) == (20, 0.05, 4, 75)


@pytest.mark.parametrize(("bars", "hit"), [(3, False), (4, True), (75, True), (76, False)])
def test_bars_since_the_prior_high(bars, hit):
    assert retest_after(bars) is hit


def test_highest_of_the_last_twenty_one_candles():
    assert not retest_after(10, flat=19)          # 앞쪽 봉이 20개가 안 되면 직전 고점이 될 수 없다
    higher = (91, 101, 89, 90)                    # 20봉 앞의 더 높은 고가까지는 비교하고, 21봉 앞은 비교하지 않는다
    assert run([FLAT, higher] + [FLAT] * 19 + [PEAK] + away(5) + [RETEST]) == {}
    assert run([higher] + [FLAT] * 20 + [PEAK] + away(5) + [RETEST]) == {27: 21}


def test_the_later_of_two_equal_highs_is_the_prior_high():
    assert run([FLAT] * 20 + [PEAK] + away(5) + [PEAK] + away(3) + [RETEST]) == {30: 26}


@pytest.mark.parametrize(("low", "hit"), [(95, True), (95.01, False)])      # 고점 100에서 정확히 5% = 95
def test_pullback_needed_before_the_retest(low, hit):
    assert retest_after(5, between=[(96, 96.5, low, 96)] * 4) is hit


def test_pullback_does_not_count_the_peak_day_or_today():
    shallow, deep = (96, 96.5, 95.5, 96), (96, 96.5, 95, 96)
    assert max(PEAK[2], RETEST[2]) <= 95          # 고점 날과 신호 날의 저가는 5% 아래지만 그 사이가 아니다
    assert not retest_after(5, between=[shallow] * 4)
    assert retest_after(5, between=[deep] + [shallow] * 3) and retest_after(5, between=[shallow] * 3 + [deep])   # 고점 다음 날과 어제


@pytest.mark.parametrize(("today", "hit"), [
    ((96.5, 97, 95, 96), True),          # 고가가 구간 아래쪽 끝과 같다
    ((96.5, 96.99, 95, 96), False),
    ((101, 103, 99, 100), True),         # 장중에 고점을 넘었지만 종가가 고점과 같다
    ((101, 103, 99, 100.01), False),
    ((96, 98, 95, 97), False),           # 양봉
    ((96, 98, 95, 96), False),           # 시가와 종가가 같은 도지는 음봉이 아니다
    ((93.2, 98, 93, 93), True),          # 역망치 모양이어도 음봉이면 된다
])
def test_conditions_of_the_retest_day(today, hit):
    assert retest_after(10, today) is hit


def test_a_new_prior_high_is_used_from_the_next_day():
    new_high = (99.5, 104, 95, 99)       # 앞 고점의 재방문이면서 자기도 새 직전 고점. 고점 구간 99.5~104
    rows = [FLAT] * 20 + [PEAK] + away(5) + [new_high] + away(3) + [(99, 99.6, 95, 96)] * 2 + [RETEST]
    assert run(rows) == {26: 20, 30: 26, 31: 26}     # 앞 고점(97~100)이었다면 고가 98인 마지막 날도 닿는다. 닿을 때마다 낸다


# --- 사용자와 확인한 정답
def shown(response):
    """{날짜: 그날의 직전 고점 재방문 신호}"""
    found = [(date, s) for date, day in response["signals"].items() for s in day if s["text"].startswith(hr.SIGNAL_TEXT)]
    assert len(dict(found)) == len(found)      # 하루에 하나
    return dict(found)


def test_frozen_daily_answers(frozen_response):
    signals = shown(frozen_response)
    assert len(signals) == 39 and {s["direction"] for s in signals.values()} == {"short"}      # 막힌 것 없이 모두 센다
    assert len({zone["date"] for zone in frozen_response["prior_high_by_date"].values()}) == 22
    assert {d: s["text"] for d, s in signals.items() if d >= "2026"} == {
        "2026-05-03": "직전 고점 재방문 · 고점 79,486", "2026-09-20": "직전 고점 재방문 · 고점 82,300",
        **dict.fromkeys(["2026-10-02", "2026-10-05", "2026-10-06"], "직전 고점 재방문 · 고점 87,396")}


def test_counts_on_the_agreed_days(frozen_response):
    def sides(date):
        return [s["direction"] for s in frozen_response["signals"][date]]
    assert sides("2026-10-05") == ["short"]                                       # 롱 0 / 숏 1, 괄호 1은 더블탑 문구
    assert list(frozen_response["double_pattern_by_date"]["2026-10-05"]) == ["short"]
    assert sides("2026-09-20") == ["short", "short"]                              # 위험 단계지만 세고, 존 숏도 그대로 둔다
    assert frozen_response["risk_by_date"]["2026-09-20"]["short"]["stage"] == "위험"
    assert [s["text"].split(" ")[0] for s in frozen_response["signals"]["2026-09-20"]] == ["직전", "존"]


def test_no_new_answers_after_the_frozen_daily_data(extended_response, frozen_response):
    assert shown(extended_response) == shown(frozen_response)


def test_forbidden_shorts_are_not_counted_and_have_no_band_or_invalidation_line(frozen_daily_data, snapshot_lines, frozen_response):
    """09-20은 위험(정배열·장대양봉)이라 센다. 이틀 전(09-18) 위로 뚫린 수평선을 하나 더 그으면 금지가 되어 막힌다."""
    broken_line = {**next(line for line in snapshot_lines if line["line_type"] == "horizontal"), "id": 9100, "price1": 78000.0}
    blocked = golden_support.daily_response(lines=[*snapshot_lines, broken_line])
    assert blocked["risk_by_date"]["2026-09-20"]["short"]["stage"] == "금지"
    signal = shown(blocked)["2026-09-20"]
    assert (signal["direction"], signal["text"]) == ("reference", "직전 고점 재방문 · 고점 82,300 - 숏 금지 (정배열·장대양봉·저항 돌파)")
    assert "2026-09-20" in frozen_response["prior_high_by_date"] and "2026-09-20" not in blocked["prior_high_by_date"]
    assert signal["invalidation"] is None and "2026-09-20" not in blocked["invalidation_lines_by_date"]
    assert "2026-09-21" in frozen_response["invalidated_by_date"] and "2026-09-21" not in blocked["invalidated_by_date"]


# --- 차트의 고점 구간 띠
def test_band_only_on_counted_days(frozen_response):
    bands = frozen_response["prior_high_by_date"]
    assert list(bands) == list(shown(frozen_response))
    assert bands["2026-10-05"] == {"date": "2026-09-21", "low": 86620.0, "top": 87395.67}
    candles = {c["date"]: c for c in frozen_response["candles"]}
    for band in bands.values():
        peak = candles[band["date"]]
        assert (band["low"], band["top"]) == (max(peak["open"], peak["close"]), peak["high"])


# --- 미래 참조 없음
def test_no_future_reference(frozen_daily_data):
    full = hr.find_high_retests(frozen_daily_data)
    for cut in sorted({cut for i, peak in full.items() for cut in (i, i + 1, peak + 1)}):     # 신호 전날까지, 그날까지, 고점 날까지
        assert hr.find_high_retests(frozen_daily_data.iloc[:cut]) == {i: peak for i, peak in full.items() if i < cut}


# --- API
def test_api_daily_only(seed_snapshot_db, weekly_offline):
    from app.main import app
    client = TestClient(app)
    body = client.get("/api/dashboard?refresh=true").json()
    assert len(body["prior_high_by_date"]) == 39 and set(body["prior_high_by_date"]["2026-10-05"]) == {"date", "low", "top"}
    weekly = client.get("/api/dashboard/weekly").json()
    assert weekly["signals"] and "prior_high_by_date" not in weekly
    assert not [s for day in weekly["signals"].values() for s in day if s["text"].startswith(hr.SIGNAL_TEXT)]
