"""직전 고점 재방문(high_retest.py) - docs/signal-redesign-spec.md 2-5e."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import golden_support
import high_retest as hr  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)


def high_retests(open_, high, low, close):
    """사용자와 확정한 기준 코드 그대로 - 고치지 않는다. {신호 행: 고점 행}. 그날 마감까지의 값만 쓴다."""
    out, peak, after_crash = {}, None, False
    for i in range(20, len(close)):
        # 1) 어제까지 정해진 고점으로 오늘 신호를 판정한다
        if peak is not None and 4 <= i - peak <= 75:
            touched = high[i] >= max(open_[peak], close[peak]) and close[i] <= high[peak]
            pulled_back = min(low[peak+1:i]) <= high[peak] * 0.95
            if touched and pulled_back and (after_crash or close[i] < open_[i]):
                out[i] = peak
        # 2) 내일부터 쓸 고점을 정한다
        top = max(high[i-20:i+1])
        if high[i] >= top:
            peak, after_crash = i, False          # 보통 직전 고점(지금 규칙)
        elif low[i] <= min(low[i-20:i+1]) and low[i] / top - 1 <= -0.20:
            peak, after_crash = None, True        # 급락 저점: 옛 고점을 지운다
        elif after_crash and (peak is None or high[i] >= high[peak]):
            peak = i                              # 급락 저점 뒤 가장 높은 캔들
    return out


def reference(df):
    return high_retests(*(df[col].tolist() for col in ("open", "high", "low", "close")))


# --- 기준 코드와 같은 결과
def test_matches_the_reference_code_on_real_candles(extended_daily_data, frozen_weekly_data):
    for df in (extended_daily_data, frozen_weekly_data):
        assert list(hr.find_high_retests(df).items()) == list(reference(df).items()) != []


@pytest.mark.parametrize("seed", range(6))
def test_matches_the_reference_code_on_random_candles(seed):
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(rng.normal(0, 0.03, 800)))
    open_ = np.append(1000, close[:-1])
    df = pd.DataFrame({
        "open": open_, "high": np.maximum(open_, close) * (1 + rng.uniform(0, 0.03, 800)),
        "low": np.minimum(open_, close) * (1 - rng.uniform(0, 0.03, 800)), "close": close,
    })
    found = hr.find_high_retests(df)
    assert list(found.items()) == list(reference(df).items())
    assert {close[i] < open_[i] for i in found} == {True, False}      # 급락 뒤 새 고점이라 양봉에 난 신호도 있다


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
    ((96, 98, 95, 97), False),           # 양봉 (보통 직전 고점이라 안 낸다)
    ((96, 98, 95, 96), False),           # 시가와 종가가 같은 도지는 음봉이 아니다
    ((93.2, 98, 93, 93), True),          # 역망치 모양이어도 음봉이면 된다
])
def test_conditions_of_the_retest_day(today, hit):
    assert retest_after(10, today) is hit


def test_a_new_prior_high_is_used_from_the_next_day():
    new_high = (99.5, 104, 95, 99)       # 앞 고점의 재방문이면서 자기도 새 직전 고점. 고점 구간 99.5~104
    rows = [FLAT] * 20 + [PEAK] + away(5) + [new_high] + away(3) + [(99, 99.6, 95, 96)] * 2 + [RETEST]
    assert run(rows) == {26: 20, 30: 26, 31: 26}     # 앞 고점(97~100)이었다면 고가 98인 마지막 날도 닿는다. 닿을 때마다 낸다


# --- 급락하면 옛 고점을 지운다. 급락 저점 캔들 뒤의 새 고점은 고가 86, 고점 구간 85~86
CRASH = (88, 89, 79, 81)                 # 최고가 100에서 21% 떨어진 최저가
NEW_PEAK = (82, 86, 81.5, 85)            # 급락 저점 캔들의 고가(89)보다 낮아도 된다: 다음 날부터 센다
LOW_AWAY = [(82, 83, 81, 82)] * 3        # 86에서 5%보다 더 되밀렸고, 고점 구간에도 새 급락 저점에도 안 닿는다
BULL, BEAR = (84, 85.5, 83, 85.2), (85.2, 85.5, 83, 84)
BEFORE = [FLAT] * 20 + [PEAK]            # 옛 직전 고점은 20행


@pytest.mark.parametrize(("today", "hit"), [
    (BEAR, True), (BULL, True), ((85, 85.5, 83, 85), True),      # 음봉, 양봉, 시가와 종가가 같은 날
    ((84, 85, 83, 84.5), True), ((84, 84.99, 83, 84.5), False),  # 몸통 위에 닿음
    ((84, 87, 83, 86), True), ((84, 87, 83, 86.01), False),      # 종가가 고점 이하
])
def test_after_a_crash_the_new_high_counts_on_any_candle_colour(today, hit):
    assert run(BEFORE + [CRASH, NEW_PEAK, *LOW_AWAY, today]) == ({26: 22} if hit else {})


@pytest.mark.parametrize(("bars", "hit"), [(3, False), (4, True), (15, True)])
def test_bars_since_the_new_high(bars, hit):
    assert bool(run(BEFORE + [CRASH, NEW_PEAK] + LOW_AWAY[:1] * (bars - 1) + [BULL])) is hit


@pytest.mark.parametrize(("low", "crashed"), [
    (79.99, True), (80.01, False),
    (80, False),      # 정확히 20%: 80 / 100 - 1이 소수 계산 오차로 -0.2에 아주 조금 못 미친다(가격에 따라 갈린다). 기준 코드도 같다
])
def test_twenty_percent_drop(low, crashed):
    rows = BEFORE + [(88, 89, low, 81), NEW_PEAK, *LOW_AWAY, BULL]
    assert run(rows) == ({26: 22} if crashed else {})
    assert run(rows) == reference(pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float))


def test_a_drop_that_is_not_the_lowest_low_is_not_a_crash():
    lower_before = [FLAT] * 19 + [(90, 91, 78, 90), PEAK]
    assert run(lower_before + [CRASH, NEW_PEAK, *LOW_AWAY, BULL]) == {}
    assert run([(90, 91, 78, 90)] + BEFORE[1:] + [CRASH, NEW_PEAK, *LOW_AWAY, BULL]) == {26: 22}      # 21봉 앞의 저가는 비교하지 않는다


@pytest.mark.parametrize(("days", "found"), [(19, {45: 41}), (20, {})])
def test_the_crash_is_measured_from_the_high_of_the_last_twenty_candles(days, found):
    """최고가 100에서 20봉 뒤의 저가 79는 급락 저점, 21봉 뒤면 비교하는 최고가가 94라서 아니다."""
    assert run(BEFORE + away(days) + [CRASH, NEW_PEAK, *LOW_AWAY, BULL]) == found


def test_the_crash_removes_the_old_high_from_the_next_day():
    crash_from_the_high = (97, 98, 79, 80)      # 옛 고점 구간에 닿은 음봉이면서 급락 저점: 그날은 옛 고점으로 판정한다
    assert run(BEFORE + away(4) + [crash_from_the_high] + [LOW_AWAY[0]] * 2 + [(97, 98, 81, 96)]) == {25: 20}


@pytest.mark.parametrize("low", [78, 79])       # 더 낮은 급락 저점, 저가가 같은 급락 저점
def test_another_crash_low_removes_the_new_high_too(low):
    second = [(82, 83, low, 80), (81, 85, 80, 84), *[(81, 82, 80, 81)] * 3, (83, 84.5, 82, 84.2)]     # 두 번째 새 고점 구간 84~85
    assert run(BEFORE + [CRASH, NEW_PEAK, *second]) == {28: 24}


@pytest.mark.parametrize(("high", "peak"), [(85.99, 22), (86, 24), (86.5, 24)])
def test_a_higher_or_equal_high_replaces_the_new_high(high, peak):
    assert run(BEFORE + [CRASH, NEW_PEAK, LOW_AWAY[0], (82, high, 81.5, 85), *LOW_AWAY, BULL]) == {28: peak}


@pytest.mark.parametrize("back", [
    [CRASH, (90, 100, 89, 98)],                 # 급락 뒤 앞 20봉과 오늘 중 최고가와 같은 고가
    [CRASH, NEW_PEAK, (90, 101, 89, 98)],
    [(97, 102, 79, 98)],                        # 한 캔들이 최고가이면서 20% 넘게 빠진 최저가: 보통 직전 고점이다
])
def test_back_to_the_ordinary_prior_high_at_a_twenty_day_high(back):
    rows, peak = BEFORE + back + [(94, 95, 92, 94)] * 3, 20 + len(back)
    assert run(rows + [(97, 99, 96, 98.5)]) == {}                         # 양봉은 다시 안 낸다
    assert run(rows + [(98.5, 99, 96, 97)]) == {peak + 4: peak}


# --- 사용자와 확인한 정답
ADDED = """2022-01-30 2022-01-31 2022-02-01 2022-06-25 2022-06-26 2022-07-07 2022-07-08 2022-09-27 2022-10-01 2022-10-02
2022-10-03 2022-10-04 2022-10-25 2024-07-10 2024-08-14 2024-08-21 2025-04-02 2025-04-21 2025-12-02 2025-12-09
2026-02-14 2026-02-15 2026-06-11 2026-06-12""".split()      # 급락하면 옛 고점을 지우는 규칙으로 새로 생긴 날


def shown(response):
    """{날짜: 그날의 직전 고점 재방문 신호}"""
    found = [(date, s) for date, day in response["signals"].items() for s in day if s["text"].startswith(hr.SIGNAL_TEXT)]
    assert len(dict(found)) == len(found)      # 하루에 하나
    return dict(found)


def test_frozen_daily_answers(frozen_response):
    signals = shown(frozen_response)
    assert len(signals) == 62 and {s["direction"] for s in signals.values()} == {"short"}      # 막힌 것 없이 모두 센다
    assert len({zone["date"] for zone in frozen_response["prior_high_by_date"].values()}) == 35
    assert set(ADDED) < set(signals) and "2022-03-02" not in signals
    assert {d: s["text"] for d, s in signals.items() if d >= "2026"} == {
        **dict.fromkeys(["2026-02-14", "2026-02-15"], "직전 고점 재방문 · 고점 72,271"),
        **dict.fromkeys(["2026-06-11", "2026-06-12"], "직전 고점 재방문 · 고점 64,235"),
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


def test_answers_after_the_frozen_daily_data(extended_response, frozen_response):
    later = {d: s for d, s in shown(extended_response).items() if d > frozen_response["date_range"]["max"]}
    assert {d: s["text"] for d, s in later.items()} == dict.fromkeys(["2026-11-27", "2026-12-01"], "직전 고점 재방문 · 고점 64,603")
    assert shown(extended_response) == {**shown(frozen_response), **later}


def test_real_candles_of_december_25_and_26(extended_daily_data):
    """규칙을 바꾼 계기: 12-09 고점(51,100) 자리로 올라온 12-25. 옛 규칙은 급락 전인 09-21의 87,396을 기억해 못 냈다."""
    two_days = pd.DataFrame([(49212.94, 50704.68, 49100.0, 49907.12), (49907.11, 50143.45, 48688.0, 49345.75)],
                            columns=["open", "high", "low", "close"])
    df = pd.concat([extended_daily_data[list(two_days.columns)], two_days], ignore_index=True)
    first, dec_9 = len(extended_daily_data), len(extended_daily_data) - 16
    assert {i: peak for i, peak in hr.find_high_retests(df).items() if i >= first} == {first: dec_9}
    assert hr.high_zone(df, dec_9) == {"low": 50433.05, "top": 51100.24}
    (signal,) = hr.retest_signals(df, {first: dec_9})[first]
    assert (signal.text, signal.invalid_above) == ("직전 고점 재방문 · 고점 51,100", 51100.24)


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
    cuts = {cut for i, peak in full.items() for cut in (i, i + 1, peak + 1)}      # 신호 전날까지, 그날까지, 고점 날까지
    for cut in sorted(cuts | set(range(0, len(frozen_daily_data), 10))):
        assert hr.find_high_retests(frozen_daily_data.iloc[:cut]) == {i: peak for i, peak in full.items() if i < cut}


# --- API
def test_api_daily_only(seed_snapshot_db, weekly_offline):
    from app.main import app
    client = TestClient(app)
    body = client.get("/api/dashboard?refresh=true").json()
    assert len(body["prior_high_by_date"]) == 62 and set(body["prior_high_by_date"]["2026-10-05"]) == {"date", "low", "top"}
    weekly = client.get("/api/dashboard/weekly").json()
    assert weekly["signals"] and "prior_high_by_date" not in weekly
    assert not [s for day in weekly["signals"].values() for s in day if s["text"].startswith(hr.SIGNAL_TEXT)]
