"""
롱 진행선(long_runs.py, docs/signal-redesign-spec.md 2-7c): 정답, 기준 코드와 같은 결과, 경계값, 미래 참조 없음, 신호와 섞이지 않는 것.
"""
import logging
import random
from collections import Counter
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import dashboard
import feature_flags
import golden_support
import long_runs as lr
import panel_signals
import pipeline
from app.main import app


# --------------------------------------------------------------------------- 기준 코드 (고치지 않는다)
def long_runs(close, longs, shorts, parts=3, stop=0.08):
    """close: 종가, longs/shorts: 날마다 개수에 센 롱/숏 수. 그날 마감까지의 값만 쓴다.
    반환: [{"start": 행, "sells": [행...], "end": 행, "status": "done" | "stopped" | "open"}] (시간순)"""
    runs, run = [], None
    for i in range(len(close)):
        if run is None:                                      # 진행 중인 것이 없을 때만 시작한다
            if longs[i] > shorts[i]:
                run = {"start": i, "sells": [], "end": i, "status": "open"}
                runs.append(run)
            continue
        run["end"] = i
        if close[i] <= close[run["start"]] * (1 - stop):     # 손절이 먼저. 이날은 파는 날로 세지 않는다
            run["status"], run = "stopped", None
        elif shorts[i] > longs[i]:
            run["sells"].append(i)
            if len(run["sells"]) == parts:
                run["status"], run = "done", None
    return runs                                              # 끝난 날에는 다시 시작하지 않는다(다음 날부터)


def counts_as_drawn(dates, lines, count):
    """날마다 그날까지 그어 둔 선/존만으로 센 (롱 수, 숏 수). dates: "YYYY-MM-DD" (UTC 일봉)
    count(lines) -> (롱 수 목록, 숏 수 목록): 그 선/존만 있을 때 패널 개수와 똑같이 센 값(위험 단계 포함)"""
    drawn_on = [line["created_at"][:10] for line in lines]   # 그은(마지막으로 고친) 날. 그날 캔들부터 쓴다
    longs, shorts, cache = [], [], {}
    for i, date in enumerate(dates):
        usable = tuple(k for k, day in enumerate(drawn_on) if day <= date)
        if usable not in cache:
            cache[usable] = count([lines[k] for k in usable])
        longs.append(cache[usable][0][i])
        shorts.append(cache[usable][1][i])
    return longs, shorts


# --------------------------------------------------------------------------- 정답
SNAPSHOT_RUNS = """
    2022-01-06~2022-01-21✕ 2022-01-22~2022-01-31 2022-02-03~2022-02-26 2022-03-11~2022-04-05
    2022-04-07~2022-04-11✕ 2022-04-12~2022-04-21 2022-04-27~2022-05-06✕ 2022-05-10~2022-05-18
    2022-05-19~2022-06-03 2022-06-09~2022-06-12✕ 2022-06-17~2022-06-25 2022-06-30~2022-07-08
    2022-07-13~2022-07-19 2022-07-26~2022-08-02 2022-08-08~2022-08-17 2022-08-29~2022-09-13
    2022-09-19~2022-10-01 2022-10-13~2022-11-09✕ 2022-11-14~2022-12-01 2022-12-17~2023-02-02
    2023-02-10~2023-03-03 2023-03-06~2023-03-09✕ 2023-03-10~2023-03-27 2023-04-20~2023-05-10
    2023-05-12~2023-06-04 2023-06-15~2023-07-06 2023-07-15~2023-07-26 2023-08-10~2023-08-17✕
    2023-08-30~2023-09-21 2023-09-28~2023-10-13 2023-10-15~2023-12-14 2023-12-18~2024-01-14
    2024-01-16~2024-01-22✕ 2024-01-23~2024-03-21 2024-03-23~2024-04-09 2024-04-14~2024-04-24
    2024-05-05~2024-05-10 2024-05-15~2024-06-07 2024-06-11~2024-06-16 2024-07-05~2024-07-10
    2024-07-13~2024-08-04 2024-08-08~2024-08-14 2024-08-17~2024-08-21 2024-08-25~2024-08-28✕
    2024-09-13~2024-10-01 2024-10-06~2024-11-17 2024-11-26~2024-12-09 2024-12-10~2024-12-25
    2024-12-27~2025-01-16 2025-01-20~2025-01-28 2025-02-03~2025-02-07 2025-02-12~2025-02-25✕
    2025-03-01~2025-03-10✕ 2025-03-14~2025-03-28 2025-04-07~2025-04-14 2025-04-20~2025-05-23
    2025-05-24~2025-06-22 2025-06-25~2025-08-02 2025-08-05~2025-08-19 2025-08-22~2025-09-09
    2025-09-12~2025-10-12 2025-10-16~2025-10-22 2025-10-23~2025-10-30 2025-10-31~2025-11-13✕
    2025-11-21~2025-12-03 2025-12-06~2026-01-07 2026-01-15~2026-01-25✕ 2026-01-30~2026-02-01✕
    2026-02-24~2026-03-05 2026-03-07~2026-03-18 2026-03-19~2026-04-06 2026-04-09~2026-05-03
    2026-05-10~2026-05-22✕ 2026-06-03~2026-06-12 2026-06-26~2026-07-24 2026-08-09~2026-09-04
    2026-10-15~2026-10-27
""".split()   # 시작~끝, ✕는 stopped

LATEST_RUNS = [   # 2026-12-24까지 + 스냅샷의 존 3개, 2026-10-15부터
    {"start": "2026-10-15", "sells": ["2026-10-25", "2026-10-26", "2026-10-27"], "end": "2026-10-27", "status": "done"},
    {"start": "2026-10-30", "sells": ["2026-11-05"], "end": "2026-11-13", "status": "stopped"},
    {"start": "2026-11-15", "sells": [], "end": "2026-11-20", "status": "stopped"},
    {"start": "2026-11-21", "sells": ["2026-11-23", "2026-11-27", "2026-12-01"], "end": "2026-12-01", "status": "done"},
    {"start": "2026-12-05", "sells": ["2026-12-07", "2026-12-08", "2026-12-23"], "end": "2026-12-23", "status": "done"},
    {"start": "2026-12-24", "sells": [], "end": "2026-12-24", "status": "open"},
]


@pytest.fixture(scope="module", autouse=True)
def _signals_of_the_answers():
    """아래 정답은 RSI2 눌림과 거래량 돌파가 생기기 전의 신호로 정한 것이라 끄고 확인한다.
    켠 결과는 test_rsi2_dip.py와 test_volume_breakout.py가 확인한다."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(feature_flags, "ENABLE_RSI2_DIP", False)
        mp.setattr(feature_flags, "ENABLE_VOLUME_BREAKOUT", False)
        yield


@pytest.fixture(scope="module")
def frozen_response():
    return golden_support.daily_response()


@pytest.fixture(scope="module")
def zones():
    return [line for line in golden_support.load_snapshot_lines() if line["line_type"] == "zone"]


@pytest.fixture(scope="module")
def extended_df():
    return golden_support.load_extended_daily_df()


@pytest.fixture(scope="module")
def latest(extended_df, zones):
    """2026-12-24까지 + 스냅샷의 존 3개"""
    return golden_support.daily_response(extended_df, zones)


def _status(runs):
    return Counter(run["status"] for run in runs)


def test_answer_snapshot(frozen_response):
    runs = frozen_response["long_runs"]
    assert [f"{r['start']}~{r['end']}{'✕' if r['status'] == 'stopped' else ''}" for r in runs] == SNAPSHOT_RUNS
    assert len(runs) == 77 and _status(runs) == {"done": 62, "stopped": 15}
    assert sum(len(r["sells"]) for r in runs) == 207
    assert Counter(r["start"][:4] for r in runs) == {"2022": 20, "2023": 12, "2024": 17, "2025": 17, "2026": 11}


def test_answer_latest(latest):
    runs = latest["long_runs"]
    assert len(runs) == 82 and _status(runs) == {"done": 64, "stopped": 17, "open": 1}
    assert [r for r in runs if r["start"] >= "2026-10-15"] == LATEST_RUNS


def test_answer_without_lines(extended_df):
    runs = golden_support.daily_response(extended_df, [])["long_runs"]
    assert [r for r in runs if r["start"] == "2026-10-15"] == [
        {"start": "2026-10-15", "sells": ["2026-10-25", "2026-10-26", "2026-10-29"], "end": "2026-10-29", "status": "done"}]


def test_lines_count_only_from_the_day_they_were_drawn(extended_df, zones, latest):
    always = [{**zone, "created_at": "2020-01-01T00:00:00+00:00"} for zone in zones]
    response = golden_support.daily_response(extended_df, always)
    assert response["long_runs"] != latest["long_runs"]


# --------------------------------------------------------------------------- 기준 코드와 비교
def test_matches_reference_on_real_candles(extended_df, latest):
    """기준 코드의 count에 dashboard 응답(그 선/존만 있을 때)의 롱/숏 개수를 그대로 넣는다."""
    lines = golden_support.load_snapshot_lines()
    dates = [candle["date"] for candle in latest["candles"]]

    def count(usable):
        signals = golden_support.daily_response(extended_df, usable)["signals"]
        return tuple([sum(s["direction"] == side for s in signals.get(day, [])) for day in dates] for side in ("long", "short"))

    longs, shorts = counts_as_drawn(dates, lines, count)
    expected = long_runs([candle["close"] for candle in latest["candles"]], longs, shorts)
    actual = golden_support.daily_response(extended_df, lines)["long_runs"]
    assert actual == lr.to_response(expected, dates)


def test_matches_reference_on_random_values():
    rng = random.Random(7)
    for _ in range(300):
        n = rng.randint(0, 80)
        close = [100.0]
        for _step in range(n):
            close.append(close[-1] * (1 + rng.uniform(-0.05, 0.05)))
        close = close[:n]
        dates = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(n)]
        lines = [{"id": k, "created_at": f"2026-0{rng.randint(1, 3)}-{rng.randint(1, 28):02d}T12:00:00+00:00"} for k in range(rng.randint(0, 5))]
        table = {k: [[rng.choice([0, 0, 1]) for _day in range(n)] for _side in range(2)] for k in range(-1, 5)}

        def count(usable, table=table, n=n):
            keys = [-1, *(line["id"] for line in usable)]
            return tuple([sum(table[k][side][i] for k in keys) for i in range(n)] for side in range(2))

        counts = lr.counts_as_drawn(dates, lines, count)
        assert counts == counts_as_drawn(dates, lines, count)
        assert lr.find_long_runs(close, *counts) == long_runs(close, *counts)


# --------------------------------------------------------------------------- 경계값
def _runs(close, longs, shorts):
    return [(r["start"], r["sells"], r["end"], r["status"]) for r in lr.find_long_runs(close, longs, shorts)]


@pytest.mark.parametrize("close, status", [(92.0, "stopped"), (92.01, "open")])
def test_stop_at_exactly_eight_percent(close, status):
    assert _runs([100, close], [1, 0], [0, 0]) == [(0, [], 1, status)]


def test_stop_wins_over_the_third_sell():
    assert _runs([100, 100, 100, 92], [1, 0, 0, 0], [0, 1, 1, 1]) == [(0, [1, 2], 3, "stopped")]
    assert _runs([100, 100, 100, 93], [1, 0, 0, 0], [0, 1, 1, 1]) == [(0, [1, 2, 3], 3, "done")]


def test_equal_counts_neither_start_nor_sell():
    assert _runs([100, 100], [1, 0], [1, 0]) == []
    assert _runs([100, 100, 100], [1, 1, 2], [0, 1, 2]) == [(0, [], 2, "open")]


@pytest.mark.parametrize("last, status", [(100, "done"), (90, "stopped")])
def test_does_not_restart_on_the_day_it_ends(last, status):
    """끝난 날에 롱이 있어도 다음 날부터 본다. 판 날에는 숏이 더 많으므로 손절한 날에만 롱이 더 많을 수 있다."""
    longs = [1, 0, 0, 3, 1] if status == "stopped" else [1, 0, 0, 1, 1]
    shorts = [0, 1, 1, 0, 0] if status == "stopped" else [0, 1, 1, 2, 0]
    assert _runs([100, 100, 100, last, 100], longs, shorts) == [(0, [1, 2] + ([3] if status == "done" else []), 3, status), (4, [], 4, "open")]


def test_new_longs_do_not_restart_a_running_one():
    assert _runs([100, 200, 185, 183], [1, 1, 1, 1], [0, 0, 0, 0]) == [(0, [], 3, "open")]


def test_does_not_sell_on_the_start_day():
    assert _runs([100], [2], [1]) == [(0, [], 0, "open")]


# --------------------------------------------------------------------------- 미래 참조 없음
@pytest.mark.parametrize("last_day", ["2026-10-26", "2026-10-27", "2026-11-14", "2026-12-07"])
def test_cutting_the_data_keeps_the_past(extended_df, zones, latest, last_day):
    cut = extended_df[extended_df["open_time"].dt.strftime("%Y-%m-%d") <= last_day].reset_index(drop=True)
    runs = golden_support.daily_response(cut, zones)["long_runs"]
    known = [run for run in latest["long_runs"] if run["start"] <= last_day]
    assert [r["start"] for r in runs] == [r["start"] for r in known]
    assert [r["sells"] for r in runs] == [[day for day in r["sells"] if day <= last_day] for r in known]
    assert [r for r in runs if r["status"] != "open"] == [r for r in known if r["end"] <= last_day and r["status"] != "open"]


def test_drawing_today_keeps_yesterday(extended_df, zones, latest):
    """오늘(마지막 캔들) 그은 선/존은 오늘 개수부터 바뀐다. 기간은 과거까지 걸쳐 있어도 된다."""
    today = {"symbol": "BTCUSDT", "interval": "1d", "created_at": "2026-12-24T09:00:00+00:00"}
    drawn = [
        {**today, "id": 900, "line_type": "zone", "time1": "2022-01-01", "price1": 60000.0, "time2": "2027-01-01", "price2": 40000.0},
        {**today, "id": 901, "line_type": "horizontal", "time1": None, "price1": 50000.0, "time2": None, "price2": None},
    ]
    response = golden_support.daily_response(extended_df, zones + drawn)
    assert response["signals"] != latest["signals"]   # 패널은 지금처럼 지난 날짜에도 쓴다

    def until_yesterday(runs):
        return [(r["start"], [d for d in r["sells"] if d < "2026-12-24"]) for r in runs if r["start"] < "2026-12-24"]

    assert until_yesterday(response["long_runs"]) == until_yesterday(latest["long_runs"])
    moved = [{**zone, "created_at": "2026-12-24T09:00:00+00:00"} for zone in zones]   # 오늘 고친 존은 오늘부터
    without = golden_support.daily_response(extended_df, [])["long_runs"]
    assert until_yesterday(golden_support.daily_response(extended_df, moved)["long_runs"]) == until_yesterday(without)


# --------------------------------------------------------------------------- 개수와 응답
def test_counts_are_the_panel_counts(frozen_daily_data, snapshot_lines):
    """선/존 일부만 골라도, 그 선/존만 있을 때의 응답과 신호가 같다."""
    df, signals, _markers = pipeline.load_dashboard_data()
    panel = panel_signals.PanelSignals(df, signals, snapshot_lines)
    dates = df["open_time"].dt.strftime("%Y-%m-%d").tolist()
    for usable in ([], snapshot_lines[1:2], snapshot_lines[2:]):
        response = golden_support.daily_response(lines=usable)
        days, _risk = panel.days(usable)
        assert {d: [(s.text, s.direction) for s, _side in day] for d, day in zip(dates, days, strict=True) if day} == {
            d: [(s["text"], s["direction"]) for s in day] for d, day in response["signals"].items()}
        longs, shorts = panel.counts(usable)
        assert sum(longs) == sum(s["direction"] == "long" for day in response["signals"].values() for s in day)
        assert sum(shorts) == sum(s["direction"] == "short" for day in response["signals"].values() for s in day)


def test_switch_off(frozen_response, monkeypatch):
    monkeypatch.setattr(feature_flags, "ENABLE_LONG_RUNS", False)
    assert golden_support.daily_response() == {**frozen_response, "long_runs": None}


def test_failure_keeps_the_chart(frozen_response, monkeypatch, caplog):
    def broken(*_args):
        raise RuntimeError("계산 실패")

    monkeypatch.setattr(lr, "counts_as_drawn", broken)
    with caplog.at_level(logging.ERROR):
        assert golden_support.daily_response() == {**frozen_response, "long_runs": []}
    assert "롱 진행선 계산 실패" in caplog.text


def test_api_fields(frozen_daily_data, seed_snapshot_db, weekly_offline, frozen_response, monkeypatch):
    monkeypatch.setitem(dashboard._cache, "data", None)
    client = TestClient(app)
    assert client.get("/api/dashboard").json()["long_runs"] == frozen_response["long_runs"]
    assert "long_runs" not in client.get("/api/dashboard/weekly").json()
