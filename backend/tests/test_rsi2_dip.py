"""RSI2 눌림 롱(rsi2_dip.py)과 끝난 날의 문구 - docs/signal-redesign-spec.md 2-1d."""
from collections import Counter

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import dashboard  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import feature_flags
import golden_support
import ma_regime
import rsi
import rsi2_dip as rd
import trend_risk
from app.main import app


# --- 기준 코드 (고치지 않는다)
def rsi2_dips(close, ema200, rsi2):
    """(신호 행 목록, {끝난 행: 신호 행})"""
    starts, ends, start = [], {}, None
    for i in range(len(close)):
        if start is None:
            if ema200[i] == ema200[i] and rsi2[i] == rsi2[i] and close[i] > ema200[i] and rsi2[i] < 10:
                starts.append(i)
                start = i
        elif close[i] > sum(close[i-4:i+1]) / 5:
            ends[i] = start
            start = None
    return starts, ends


def reference(df):
    return rsi2_dips(df["close"].tolist(), df["EMA200"].tolist(), rsi.compute_rsi_wilder(df["close"], 2).tolist())


@pytest.fixture(scope="module", autouse=True)
def _without_volume_breakouts():
    """아래 개수는 RSI2 눌림만 더했을 때의 정답이라 거래량 돌파를 끄고 확인한다. 둘 다 켠 결과는 test_volume_breakout.py가 확인한다."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(feature_flags, "ENABLE_VOLUME_BREAKOUT", False)
        yield


@pytest.fixture(scope="module")
def frozen():
    return golden_support.daily_response()


@pytest.fixture(scope="module")
def latest(extended_daily_data, snapshot_lines):
    """2026-12-24까지 + 존 3개"""
    return golden_support.daily_response(extended_daily_data, [line for line in snapshot_lines if line["line_type"] == "zone"])


# --- 기준 코드와 같은 결과
@pytest.mark.parametrize("data", ["frozen_daily_data", "extended_daily_data"])
def test_matches_the_reference_code_on_real_candles(request, data):
    df = ma_regime.compute_ma_regime(request.getfixturevalue(data))
    assert rd.find_dips(df) == reference(df) != ([], {})


def random_candles(seed, n=1000):
    close = 1000 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.001, 0.03, n)))
    return ma_regime.compute_ma_regime(pd.DataFrame({
        "open_time": pd.date_range("2020-01-01", periods=n, tz="UTC"), "open": close, "high": close * 1.01, "low": close * 0.99,
        "close": close, "volume": 1.0}))


def test_matches_the_reference_code_on_random_candles():
    found = [(rd.find_dips(df), reference(df)) for df in map(random_candles, range(8))]
    assert all(actual == expected for actual, expected in found)
    assert sum(len(starts) for (starts, _ends), _ in found) >= 50


# --- 경계값. RSI 값은 직접 넣는다
def run(monkeypatch, close, rsi2, ema200=90.0):
    monkeypatch.setattr(rsi, "compute_rsi_wilder", lambda c, period: pd.Series(rsi2, index=c.index, dtype=float))
    df = pd.DataFrame({"close": close}, dtype=float).assign(EMA200=ema200)
    found = rd.find_dips(df)
    assert found == reference(df)
    return found


FLAT = [100.0] * 5


def test_constants():
    assert (rd.RSI_PERIOD, rd.RSI_BELOW, rd.EXIT_MEAN_DAYS) == (2, 10, 5)
    assert feature_flags.ENABLE_RSI2_DIP is True


@pytest.mark.parametrize(("rsi2", "hit"), [(10.0, False), (9.99, True), (np.nan, False)])
def test_rsi_must_be_below_ten(monkeypatch, rsi2, hit):
    assert run(monkeypatch, [*FLAT, 95], [50] * 5 + [rsi2])[0] == ([5] if hit else [])


@pytest.mark.parametrize(("ema200", "hit"), [(95.0, False), (94.99, True), (np.nan, False)])
def test_close_must_be_above_the_ema200(monkeypatch, ema200, hit):
    assert run(monkeypatch, [*FLAT, 95], [50] * 5 + [5], ema200)[0] == ([5] if hit else [])


def test_ends_only_above_the_five_day_mean(monkeypatch):
    """신호 뒤에는 RSI가 계속 낮아도 다시 안 띄운다. 종가가 5일 평균과 같은 날은 끝이 아니다."""
    assert run(monkeypatch, [100] * 10, [50] * 5 + [5] * 5) == ([5], {})
    assert run(monkeypatch, [100] * 9 + [100.01], [50] * 5 + [5] * 5) == ([5], {9: 5})


def test_does_not_end_on_the_signal_day_or_restart_on_the_end_day(monkeypatch):
    close = [100] * 5 + [101, 102, 103]       # 신호 날에도 종가가 5일 평균보다 높다
    assert run(monkeypatch, close, [50] * 5 + [5] * 3) == ([5, 7], {6: 5})


# --- 미래 참조 없음
def test_no_future_reference(extended_daily_data):
    df = ma_regime.compute_ma_regime(extended_daily_data)
    starts, ends = rd.find_dips(df)
    for cut in sorted({cut for i in [*starts, *ends] for cut in (i, i + 1)}):
        assert rd.find_dips(ma_regime.compute_ma_regime(extended_daily_data.iloc[:cut])) == (
            [i for i in starts if i < cut], {end: start for end, start in ends.items() if end < cut})


# --- 사용자와 확인한 정답
ANSWERS = """
    2023-02-05 2023-02-09 2023-02-24 2023-03-03 2023-04-17 2023-04-21 2023-05-01 2023-05-08 2023-06-05 2023-07-06 2023-07-18
    2023-08-16 2023-11-14 2023-12-11
    2024-01-12 2024-01-22 2024-02-23 2024-03-16 2024-04-02 2024-04-13 2024-04-28 2024-05-01 2024-06-11 2024-06-18 2024-07-31
    2024-09-30 2024-10-09 2024-11-04 2024-11-25 2024-12-19
    2025-01-28 2025-02-02 2025-02-24 2025-05-29 2025-06-05 2025-06-20 2025-07-31 2025-08-18 2025-09-22 2025-10-10 2025-10-16
    2026-09-10 2026-10-07 2026-10-25
""".split()


def shown(response):
    return {date: s for date, day in response["signals"].items() for s in day if s["text"].startswith("RSI2")}


def counts(response):
    return tuple(sum(s["direction"] == d for day in response["signals"].values() for s in day) for d in ("long", "short", "reference"))


def runs(response):
    found = response["long_runs"]
    return len(found), dict(Counter(run["status"] for run in found)), sum(len(run["sells"]) for run in found)


def test_answers(frozen, latest):
    signals = shown(frozen)
    assert list(signals) == ANSWERS and len(ANSWERS) == 44
    assert {(s["text"], s["direction"], s["invalidation"]) for s in signals.values()} == {("RSI2 눌림", "long", None)}
    assert (counts(frozen), len(frozen["signals"])) == ((373, 427, 170), 725)
    assert (signals["2024-05-01"]["risk"]["stage"], shown(latest)["2026-10-30"]["risk"]["stage"]) == ("위험", "위험")
    assert list(shown(latest)) == [*ANSWERS, "2026-10-30"]


def test_end_day_answers(frozen, latest):
    ends = frozen["rsi2_end_by_date"]
    assert [text for text in ends.values()] == [f"RSI2 눌림 종료 · {date[5:]} 신호" for date in ANSWERS]    # 44번 모두 끝난 날이 있다
    recent = {"2026-09-14": "09-10", "2026-10-11": "10-07", "2026-10-27": "10-25"}
    assert {date: text for date, text in ends.items() if date >= "2026"} == {d: f"RSI2 눌림 종료 · {s} 신호" for d, s in recent.items()}
    assert latest["rsi2_end_by_date"] == {**ends, "2026-11-04": "RSI2 눌림 종료 · 10-30 신호"}


def test_long_runs_with_the_new_longs(frozen, latest):
    """진행선의 규칙은 그대로이고 롱 개수가 늘어서 결과만 바뀐다."""
    assert runs(frozen)[0] == 79 and runs(latest)[0] == 84


def test_switched_off_is_the_same_as_before(monkeypatch, frozen):
    monkeypatch.setattr(feature_flags, "ENABLE_RSI2_DIP", False)
    off = golden_support.daily_response()
    assert {key for key in off if off[key] != frozen[key]} == {"signals", "long_runs", "rsi2_end_by_date"}
    assert off["rsi2_end_by_date"] == {} and (counts(off), len(off["signals"])) == ((329, 427, 170), 706)
    kept = {date: rest for date, day in frozen["signals"].items() if (rest := [s for s in day if s["text"] != "RSI2 눌림"])}
    assert off["signals"] == kept and runs(off) == (77, {"done": 62, "stopped": 15}, 207)


# --- 위험 단계
def made_response(monkeypatch, ema9):
    """30일 완만히 오르다가 01-31에 6% 떨어지고(장대음봉 + 20일 최저가 붕괴, 종가 = EMA200이라 신호는 아님) 02-01에 더 눌린 뒤 되오른다.
    EMA9 < EMA20이면 역배열까지 세 조건을 모두 충족한다."""
    close = [100 + i * 0.05 for i in range(30)] + [95.0, 94.5, 101.0]
    df = pd.DataFrame({"open": [close[0], *close[:-1]], "close": close}, dtype=float)
    df = df.assign(
        open_time=pd.date_range("2026-01-01", periods=len(df), tz="UTC"), high=df[["open", "close"]].max(axis=1) + 0.1,
        low=df[["open", "close"]].min(axis=1) - 0.1, volume=1.0, EMA9=ema9, EMA20=60.0, EMA50=70.0, EMA200=[95.0 if c == 95 else 80.0 for c in close], rsi=50.0)
    monkeypatch.setattr(dashboard, "_get_base_data", lambda _force: (df, {}, []))
    return dashboard.get_dashboard_data()


def test_forbidden_stage_removes_the_signal_and_its_end(monkeypatch):
    allowed = made_response(monkeypatch, ema9=65.0)
    assert (allowed["risk_by_date"]["2026-02-01"]["long"]["stage"], shown(allowed)["2026-02-01"]["direction"]) == ("위험", "long")
    assert allowed["rsi2_end_by_date"] == {"2026-02-02": "RSI2 눌림 종료 · 02-01 신호"}
    forbidden = made_response(monkeypatch, ema9=50.0)
    blocked = shown(forbidden)["2026-02-01"]
    assert (blocked["direction"], blocked["risk"]["stage"]) == ("reference", "금지") and trend_risk.FORBIDDEN_COUNT == 3
    assert forbidden["rsi2_end_by_date"] == {}


def test_api_fields(frozen_daily_data, seed_snapshot_db, weekly_offline, frozen, monkeypatch):
    monkeypatch.setitem(dashboard._cache, "data", None)
    client = TestClient(app)
    assert client.get("/api/dashboard").json()["rsi2_end_by_date"] == frozen["rsi2_end_by_date"]
    assert "rsi2_end_by_date" not in client.get("/api/dashboard/weekly").json()
