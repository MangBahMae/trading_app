"""무효선(invalidation.py) - docs/signal-redesign-spec.md 2-5d."""
import re
from collections import Counter

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import crash_retest  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import golden_support
import high_retest  # noqa: E402
import invalidation as inv  # noqa: E402
import selling_climax  # noqa: E402
import trend_risk  # noqa: E402
from signal_types import Signal  # noqa: E402

CLIMAX, RETEST, HIGH = selling_climax.SIGNAL_TEXT, crash_retest.SIGNAL_TEXT, high_retest.SIGNAL_TEXT


def signal(name=CLIMAX, price=100.0):
    return Signal(f"{name} · 문구", "long", invalid_below=price)


def short_signal(price=100.0):
    return Signal(f"{HIGH} · 문구", "short", invalid_above=price)


def end_of(closes_after, make=signal, price=100.0):
    """첫 날 신호가 난 뒤의 종가들로 (선이 끝나는 날이 신호에서 몇 봉 뒤인지, 무효인지)."""
    tracked, = inv.track([(0, make(price=price))], [price, *closes_after])
    return tracked.end, tracked.broken


# --- 무효된 날과 선의 끝
def test_only_a_close_below_the_price_invalidates():
    assert end_of([100, 99.99, 90]) == (2, True)        # 종가가 무효선과 같은 날은 무효가 아니다. 처음 깨진 날에서 끝난다
    assert end_of([100] * 25) == (20, False)


def test_checks_twenty_bars_after_the_signal():
    assert inv.INVALIDATION_BARS == 20
    assert end_of([101] * 19 + [99] + [101] * 5) == (20, True)
    assert end_of([101] * 20 + [99] * 5) == (20, False)


def test_line_ends_at_the_last_candle_when_candles_run_out():
    assert end_of([101, 102]) == (2, False)
    assert end_of([]) == (0, False)                     # 마지막 캔들에 난 신호


def test_short_is_invalidated_by_the_first_close_above_the_price():
    assert end_of([100, 80, 100.01, 110], short_signal) == (3, True)      # 종가가 무효선과 같은 날과 더 내려간 날은 무효가 아니다
    assert end_of([100] * 25, short_signal) == (20, False)
    assert end_of([99] * 19 + [101] + [99] * 5, short_signal) == (20, True)
    assert end_of([99] * 20 + [101] * 5, short_signal) == (20, False)


# --- 가격
@pytest.mark.parametrize(("lows", "price"), [((890, 880), 880), ((870, 880), 870)])
def test_price_of_a_selling_climax_is_the_lower_of_the_two_lows(lows, price):
    df = pd.DataFrame({"open": [1000.0, 900.0], "low": lows, "close": [900.0, 890.0], "volume": [500.0, 450.0]})
    assert [s.invalid_below for s in selling_climax.compute_selling_climax_signals(df)[1]] == [price]


@pytest.mark.parametrize(("lows", "price"), [((80, 81), 80), ((80, 79), 79)])
def test_price_of_a_retest_is_the_lower_of_the_crash_low_and_today(lows, price):
    signals = crash_retest.retest_signals(pd.DataFrame({"low": lows}), {1: 0})
    assert signals == {1: [Signal("급락 저점 재방문 · 저점 80", "long", invalid_below=price)]}


@pytest.mark.parametrize(("highs", "price"), [((100, 99), 100), ((100, 103), 103)])
def test_price_of_a_high_retest_is_the_higher_of_the_prior_high_and_today(highs, price):
    signals = high_retest.retest_signals(pd.DataFrame({"high": highs}), {1: 0})
    assert signals == {1: [Signal("직전 고점 재방문 · 고점 100", "short", invalid_above=price)]}


def test_blocked_signals_lose_their_price():
    forbidden = dict.fromkeys(("long", "short"), trend_risk.Risk(3, ("가", "나", "다")))
    [(blocked, _), (blocked_short, _)] = trend_risk.apply_risk([signal(RETEST), short_signal()], forbidden, trend_risk.OTHER)
    [(exempt, _)] = trend_risk.apply_risk([signal()], forbidden, trend_risk.CLIMAX)
    assert (blocked_short.direction, inv.boundary(blocked_short)) == ("reference", None)
    assert (blocked.direction, blocked.invalid_below, exempt.direction, exempt.invalid_below) == ("reference", None, "long", 100.0)
    assert inv.signal_text(blocked) is None and inv.signal_text(exempt) == "100 아래로 마감하면 무효"


# --- 문구와 선
def test_same_name_and_price_share_one_text_and_same_price_shares_one_line():
    dates = [f"2026-11-{day:02d}" for day in range(1, 7)]
    signals = [(0, signal(CLIMAX)), (1, signal(RETEST)), (2, signal(CLIMAX)), (2, signal(RETEST)), (3, signal(RETEST, 99.0))]
    tracked = inv.track(signals, [110, 110, 110, 110, 99.5, 98])
    assert inv.broken_texts(tracked, dates) == {
        4: ["11-01, 11-03 투매 소진 무효 · 100 아래로 마감", "11-02, 11-03 급락 저점 재방문 무효 · 100 아래로 마감"],
        5: ["11-04 급락 저점 재방문 무효 · 99 아래로 마감"]}
    broken = {"price": 100.0, "end": "2026-11-05", "broken": True}
    assert inv.chart_lines(tracked, dates) == {
        "2026-11-01": [broken], "2026-11-02": [broken], "2026-11-03": [broken],
        "2026-11-04": [{"price": 99.0, "end": "2026-11-06", "broken": True}]}


def test_short_texts_and_lines():
    dates = [f"2026-11-{day:02d}" for day in range(1, 7)]
    signals = [(0, short_signal()), (1, short_signal()), (2, short_signal(103.0)), (2, signal(RETEST, 95.0)), (3, short_signal(110.0))]
    tracked = inv.track(signals, [90, 98, 99, 98, 101, 104])
    assert inv.signal_text(short_signal(87395.67)) == "87,396 위로 마감하면 무효"
    assert inv.broken_texts(tracked, dates) == {
        4: ["11-01, 11-02 직전 고점 재방문 무효 · 100 위로 마감"], 5: ["11-03 직전 고점 재방문 무효 · 103 위로 마감"]}
    assert inv.chart_lines(tracked, dates)["2026-11-03"] == [       # 같은 날 롱의 무효선은 따로 긋고, 위로 마감해도 안 깨진다
        {"price": 103.0, "end": "2026-11-06", "broken": True}, {"price": 95.0, "end": "2026-11-06", "broken": False}]


# --- 사용자와 확인한 정답
def outcomes(response):
    """{(신호 이름, 신호 날짜): 차트 선} - 패널 문구에 적힌 가격으로 신호와 선을 맞춘다."""
    lines = {(date, f"{line['price']:,.0f}"): line
             for date, day in response["invalidation_lines_by_date"].items() for line in day}
    shown = {(s["text"].split(" · ")[0], date): lines.pop((date, s["invalidation"].split(" ")[0]))
             for date, day in response["signals"].items() for s in day if s["invalidation"]}
    assert not lines      # 신호 없는 선은 없다
    return shown


def chart_line(price, end, broken):
    return {"price": price, "end": end, "broken": broken}


def test_frozen_daily_answers(frozen_response):
    shown = outcomes(frozen_response)
    assert Counter((name, shown[name, date]["broken"]) for name, date in shown) == {
        (CLIMAX, True): 24, (CLIMAX, False): 15, (RETEST, True): 6, (RETEST, False): 19, (HIGH, True): 31, (HIGH, False): 31}
    texts = frozen_response["invalidated_by_date"]
    assert texts["2026-06-30"] == [
        "06-10, 06-27 급락 저점 재방문 무효 · 59,131 아래로 마감", "06-29 급락 저점 재방문 무효 · 58,900 아래로 마감"]
    assert shown[CLIMAX, "2025-11-21"] == chart_line(80600.0, "2025-12-11", False)     # 20봉 안에 안 깨짐
    # 무효된 날의 문구에는 무효된 신호 61개의 날짜가 한 번씩 나온다
    listed = []
    for date, day_texts in texts.items():
        for text in day_texts:
            days, name, way = re.fullmatch(r"([\d, -]+) (.+) 무효 · [\d,]+ (위로|아래로) 마감", text).groups()
            assert way == ("위로" if name == HIGH else "아래로")
            listed += [(date, day, name) for day in days.split(", ")]
    assert sorted(listed) == sorted((end["end"], date[5:], name) for (name, date), end in shown.items() if end["broken"])


def test_frozen_daily_answers_for_shorts(frozen_response):
    shown = {date: line for (name, date), line in outcomes(frozen_response).items() if name == HIGH}
    assert shown["2026-10-05"] == chart_line(87395.67, "2026-10-25", False)      # 20봉 안에 안 깨짐
    assert shown["2024-12-05"] == chart_line(104088.0, "2024-12-15", True)       # 당일 고가가 직전 고점(99,588)보다 높다
    candle = {c["date"]: c for c in frozen_response["candles"]}["2024-07-29"]
    assert candle["high"] > 69399.99 > candle["close"]                           # 꼬리만 올라간 날은 무효가 아니다
    assert shown["2024-07-27"] == chart_line(69399.99, "2024-08-16", False)
    texts = {date: [text for text in day if HIGH in text] for date, day in frozen_response["invalidated_by_date"].items()}
    texts = {date: day for date, day in texts.items() if day}
    assert list(texts) == ["2022-02-04", "2022-07-18", "2022-07-19", "2022-10-26", "2023-02-15", "2023-04-10", "2023-07-13",
                           "2023-11-01", "2024-07-14", "2024-08-23", "2024-11-20", "2024-12-15", "2025-04-22", "2025-08-13",
                           "2025-12-03", "2026-03-04", "2026-05-04", "2026-06-13", "2026-09-21"]
    assert texts["2023-07-13"] == ["07-04, 07-05 직전 고점 재방문 무효 · 31,432 위로 마감"]
    assert texts["2024-12-15"] == ["12-05, 12-09, 12-12, 12-14 직전 고점 재방문 무효 · 104,088 위로 마감"]
    assert texts["2026-05-04"] == ["05-03 직전 고점 재방문 무효 · 79,486 위로 마감"]
    assert texts["2026-06-13"] == ["06-11 직전 고점 재방문 무효 · 64,235 위로 마감", "06-12 직전 고점 재방문 무효 · 64,394 위로 마감"]
    assert texts["2026-09-21"] == ["09-20 직전 고점 재방문 무효 · 82,300 위로 마감"]


def test_only_counted_signals_have_a_price(frozen_response):
    expected = {"long": ((CLIMAX, RETEST), "아래로 마감하면 무효"), "short": ((HIGH,), "위로 마감하면 무효")}
    for day in frozen_response["signals"].values():
        for s in day:
            names, ending = expected.get(s["direction"], ((), ""))
            assert (s["invalidation"] is not None) == s["text"].startswith(names)
            assert s["invalidation"] is None or s["invalidation"].endswith(ending)


def test_answers_after_the_frozen_daily_data(extended_response):
    shown = {key: value for key, value in outcomes(extended_response).items() if key[1] > "2026-11-14"}
    last = extended_response["date_range"]["max"]
    assert shown[CLIMAX, "2026-11-15"] == chart_line(62006.0, "2026-11-19", True)
    assert {c["date"]: round(c["close"]) for c in extended_response["candles"]}["2026-11-19"] == 61987
    assert shown[CLIMAX, "2026-11-21"] == chart_line(55130.0, "2026-12-03", True)
    assert all(shown[RETEST, date] == chart_line(55130.0, "2026-12-03", True) for date in ("2026-11-25", "2026-11-29", "2026-11-30"))
    assert shown[CLIMAX, "2026-12-05"] == shown[RETEST, "2026-12-16"] == chart_line(40832.87, last, False)     # 아직 안 깨짐
    texts = extended_response["invalidated_by_date"]
    assert texts["2026-11-19"] == ["11-15 투매 소진 무효 · 62,006 아래로 마감"]
    assert texts["2026-12-03"] == [
        "11-21 투매 소진 무효 · 55,130 아래로 마감", "11-25, 11-29, 11-30 급락 저점 재방문 무효 · 55,130 아래로 마감"]


def test_not_a_signal_and_not_a_risk(extended_response):
    assert not [s for day in extended_response["signals"].values() for s in day if "무효" in s["text"]]
    assert not [c for day in extended_response["risk_by_date"].values() for side in day.values() for c in side["conditions"] if "무효" in c]


# --- 미래 참조 없음: 데이터를 잘라도 그날까지의 신호와 패널 문구가 같다
@pytest.mark.parametrize("last", [
    "2022-05-24", "2026-06-10",      # 신호 날(2022-05-24은 투매 소진과 재방문이 같이 난 날)
    "2026-06-29", "2026-06-30",      # 무효되기 전날과 무효된 날
    "2024-12-14", "2024-12-15",      # 숏: 신호 날이자 무효되기 전날, 무효된 날
    "2026-05-03", "2026-05-04", "2026-10-05",
    "2026-06-07", "2026-06-12",      # 급락 뒤 새 고점이 된 날, 그 고점의 재방문
])
def test_no_future_reference(frozen_daily_data, frozen_response, last):
    cut = golden_support.daily_response(frozen_daily_data[frozen_daily_data["open_time"] <= pd.Timestamp(last, tz="UTC")])
    assert cut["date_range"]["max"] == last
    for field in ("signals", "risk_by_date", "crash_low_by_date", "prior_high_by_date", "invalidated_by_date"):
        assert cut[field] == {date: value for date, value in frozen_response[field].items() if date <= last}, field
    # 차트 선만 이후 캔들을 쓴다: 그날까지만 있으면 그날 신호의 선은 그날에서 끝난다
    assert all((end["end"], end["broken"]) == (last, False) for end in cut["invalidation_lines_by_date"].get(last, []))


# --- API
def test_api_daily_only(seed_snapshot_db, weekly_offline):
    from app.main import app
    client = TestClient(app)
    body = client.get("/api/dashboard?refresh=true").json()
    assert body["invalidation_lines_by_date"]["2026-06-29"] == [chart_line(58900.01, "2026-06-30", True)]
    assert len(body["invalidated_by_date"]["2026-06-30"]) == 2
    assert [s["invalidation"] for s in body["signals"]["2026-06-29"] if s["text"].startswith(RETEST)] == ["58,900 아래로 마감하면 무효"]
    assert body["invalidation_lines_by_date"]["2026-05-03"] == [chart_line(79485.66, "2026-05-04", True)]
    assert [s["invalidation"] for s in body["signals"]["2026-05-03"]] == ["79,486 위로 마감하면 무효"]
    weekly = client.get("/api/dashboard/weekly").json()
    assert weekly["signals"] and not {"invalidated_by_date", "invalidation_lines_by_date"} & set(weekly)
    assert not any("invalidation" in s for day in weekly["signals"].values() for s in day)
