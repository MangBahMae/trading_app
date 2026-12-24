"""추세 값과 추세 반대 진입 위험 단계(trend_risk.py) - docs/signal-redesign-spec.md 2-6, 2-7."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import dashboard  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import trend_risk as tr  # noqa: E402
from signal_types import Signal  # noqa: E402

NAN = float("nan")


def make(closes, opens=None, ema50=None, ema200=None, spread=1.0):
    """기본: EMA9/20은 없음(추세 없음), 몸통 0, 고저폭 ±spread."""
    n = len(closes)
    opens = closes if opens is None else opens
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=n, tz="UTC"),
        "open": [float(o) for o in opens], "close": [float(c) for c in closes],
        "high": [max(o, c) + spread for o, c in zip(opens, closes)], "low": [min(o, c) - spread for o, c in zip(opens, closes)],
        "EMA9": [NAN] * n, "EMA20": [NAN] * n, "EMA50": ema50 or [NAN] * n, "EMA200": ema200 or [NAN] * n,
    })


def conds(df, side, lines=()):
    return [r.conditions for r in tr.compute_risk(df, list(lines))[side]]


def broken(df, side, lines=()):
    label = tr.CONDITION_LABELS[side][2]
    return [i for i, c in enumerate(conds(df, side, lines)) if label in c]


def hline(price):
    return {"id": 1, "line_type": "horizontal", "time1": None, "price1": price, "time2": None, "price2": None, "created_at": "x"}


def zone(top, bottom, time1="2025-01-01", time2="2025-12-31"):
    return {"id": 2, "line_type": "zone", "time1": time1, "price1": top, "time2": time2, "price2": bottom, "created_at": "x"}


def test_constants():
    assert (tr.BREAK_ACTIVE_BARS, tr.BREAK_RANGE_DAYS, tr.DANGER_COUNT, tr.FORBIDDEN_COUNT) == (2, 20, 2, 3)


def test_trend_values():
    df = pd.DataFrame({"EMA9": [3, 1, 2, 2, NAN], "EMA20": [2, 2, 2, 1, 1], "EMA50": [1, 3, 1, 3, 1]})
    assert tr.compute_trend(df) == ["정배열", "역배열", "없음", "없음", "없음"]


# --- 조건 2: 장대봉
def test_big_candle_lasts_two_days_and_not_on_its_own_day():
    df = make([100, 96.5, 96.5, 96.5, 96.5], [100, 100, 96.5, 96.5, 96.5])   # 정확히 3.5% 음봉
    assert conds(df, "long") == [(), (), ("장대음봉",), ("장대음봉",), ()]
    assert conds(df, "short") == [()] * 5
    df = make([100, 103.5, 103.5, 103.5, 103.5], [100, 100, 103.5, 103.5, 103.5])
    assert conds(df, "short") == [(), (), ("장대양봉",), ("장대양봉",), ()]


def test_three_bar_plunge_counts_as_the_big_candle_condition():
    # 하루 -3%씩은 장대봉이 아니지만 갭을 포함한 3봉 누적이 -12%를 넘는다
    df = make([97, 92, 87, 87, 87, 87], [100, 95, 90, 87, 87, 87])
    assert [i for i, c in enumerate(conds(df, "long")) if "장대음봉" in c] == [3, 4]


# --- 조건 3: 지지 붕괴 / 저항 돌파
def test_line_break_lasts_two_days_after_the_break_day():
    assert broken(make([101, 99, 99, 99, 99]), "long", [hline(100)]) == [2, 3]
    assert broken(make([99, 101, 101, 101, 101]), "short", [hline(100)]) == [2, 3]
    assert broken(make([101, 99, 99, 99, 99]), "short", [hline(100)]) == []


def test_trend_line_break_counts_only_between_its_two_points():
    trend = lambda end: {"id": 7, "line_type": "trend", "time1": "2025-01-01", "price1": 100.0,  # noqa: E731
                         "time2": end, "price2": 100.0}
    df = make([101, 101, 99, 99, 99, 99])                                       # 01-03에 이탈
    assert broken(df, "long", [trend("2025-01-02")]) == []                      # 끝난 뒤의 이탈은 없는 일이다
    assert broken(df, "long", [trend("2025-01-03")]) == []                      # 이탈한 날 끝나면 다음 날부터 선이 없다
    assert broken(df, "long", [trend("2025-01-04")]) == [3]
    assert broken(df, "long", [trend("2025-01-05")]) == [3, 4]
    assert broken(df, "long", [trend("2025-02-01")]) == [3, 4]                  # 끝점이 미래


def test_recovering_the_line_clears_it_and_it_stays_cleared():
    assert broken(make([101, 99, 101, 101]), "long", [hline(100)]) == []       # 바로 다음 날(오늘 포함) 되찾음
    assert broken(make([101, 99, 99, 101]), "long", [hline(100)]) == [2]       # 이틀째에 되찾음
    assert broken(make([101, 99, 100, 99]), "long", [hline(100)]) == [2, 3]    # 정확히 선 위 마감은 되찾은 게 아니다
    # 되찾았다가 다시 깨지면 새로 이틀을 센다 (깨진 당일 3은 해당 없음)
    assert broken(make([101, 99, 101, 99, 99, 99, 99]), "long", [hline(100)]) == [4, 5]


def test_every_broken_place_must_be_recovered():
    lines = [hline(100), hline(105)]
    assert broken(make([110, 95, 102, 102]), "long", lines) == [2, 3]          # 100은 되찾고 105는 아직
    assert broken(make([110, 95, 106, 106]), "long", lines) == []


@pytest.mark.parametrize("col", ["ema50", "ema200"])
def test_ema_uses_the_value_of_the_day_being_compared(col):
    # 1일째 100 아래로 이탈. 2일째 종가 97은 이탈한 날 값(100)보다 낮지만 그날 EMA(96)보다 높아 풀린다
    assert broken(make([101, 95, 97, 97], **{col: [100.0, 100.0, 96.0, 96.0]}), "long") == []
    assert broken(make([101, 95, 97, 97], **{col: [100.0, 100.0, 98.0, 98.0]}), "long") == [2, 3]


def test_zone_is_recovered_only_beyond_its_far_edge():
    z = [zone(100, 90)]
    assert broken(make([105, 85, 95, 95]), "long", z) == [2, 3]     # 존 안 마감은 안 풀림
    assert broken(make([105, 85, 101, 101]), "long", z) == []
    assert broken(make([85, 105, 95, 95]), "short", z) == [2, 3]
    assert broken(make([85, 105, 89, 89]), "short", z) == []
    # 존이 끝난 뒤에도 유효 기간과 되찾는 기준은 그대로다
    assert broken(make([105, 85, 85, 85]), "long", [zone(100, 90, time2="2025-01-02")]) == [2, 3]


def test_twenty_day_low_uses_the_previous_twenty_days_and_the_value_at_the_break():
    flat = [100.0] * 20                                              # 저가 99, 고가 101
    assert broken(make(flat + [98, 98, 98, 98]), "long") == [21, 22]
    assert broken(make(flat + [99, 99, 99]), "long") == []           # 최저가와 같으면 붕괴 아님
    assert broken(make(flat[:19] + [98, 98, 98]), "long") == []      # 앞 20일이 안 됨
    # 깨질 때 값(99) 위로 마감하면 풀린다. 그 사이 새 최저가(97)는 기준이 아니다
    assert broken(make(flat + [98, 98.5, 99.5]), "long") == [21]
    assert broken(make(flat + [102, 102, 100.5]), "short") == [21]


def test_all_three_conditions_in_order():
    df = make([110, 100, 100], [110, 110, 100])
    df["EMA9"], df["EMA20"], df["EMA50"] = 1.0, 2.0, 300.0
    risk = tr.compute_risk(df, [hline(105)])["long"][2]
    assert risk == (3, ("역배열", "장대음봉", "지지 붕괴")) and risk.stage == "금지"
    assert tr.compute_risk(df, [hline(105)])["short"][2].stage == "없음"


# --- 단계별 처리
LABELS = ("역배열", "장대음봉", "지지 붕괴")


def applied(level, text, direction="long", kind=tr.OTHER):
    names = tr.CONDITION_LABELS["short" if direction == "short" else "long"][:level]
    risk = tr.Risk(level, names)
    none = tr.Risk(0, ())
    day = {"long": none, "short": risk} if direction == "short" else {"long": risk, "short": none}
    [(s, side)] = tr.apply_risk([Signal(text, direction, near_zone=True)], day, kind)
    assert s.near_zone is True
    return s.text, s.direction, side


@pytest.mark.parametrize(("text", "kind", "first_blocked"), [
    ("7.0% 하락 뒤 도지", tr.CANDLE, 2), ("장악형 상승 - 롱 신호", tr.ENGULFING, 2),
    ("EMA50 지지", tr.OTHER, 3), ("매물소진 - 매수 신호", tr.OTHER, 3), ("투매 소진", tr.CLIMAX, None),
])
def test_long_table(text, kind, first_blocked):
    for level in range(4):
        got = applied(level, text, "long", kind)
        if first_blocked is not None and level >= first_blocked:
            assert got == (f"{text} - 롱 {'위험' if level == 2 else '금지'} ({'·'.join(LABELS[:level])})", "reference", "long")
        else:
            assert got == (text, "long", "long")


def test_short_table():
    assert applied(1, "장악형 하락 - 숏 신호", "short") == ("장악형 하락 - 숏 신호", "short", "short")
    assert applied(2, "장악형 하락 - 숏 신호", "short") == ("장악형 하락 - 숏 신호 - 숏 위험 (정배열·장대양봉)", "reference", "short")
    assert applied(2, "3.9% 상승 뒤 도지", "short", tr.CANDLE)[0] == "3.9% 상승 뒤 도지 - 숏 위험 (정배열·장대양봉)"
    assert applied(2, "EMA50 저항", "short") == ("EMA50 저항", "short", "short")
    assert applied(3, "EMA50 저항", "short")[0] == "EMA50 저항 - 숏 금지 (정배열·장대양봉·저항 돌파)"
    assert applied(3, "가정", "short", tr.CLIMAX)[1] == "reference"      # 숏 금지에는 예외가 없다


def test_reference_signals_are_left_alone():
    for text in ("장악형 상승 - 롱 신호 (급락 구간 - 카운트 제외)", "장악형 하락 - 숏 신호 (시세분출 구간 - 카운트 제외)"):
        assert applied(3, text, "reference", tr.ENGULFING) == (text, "reference", None)


def test_only_trend_signals_are_dropped():
    keep = [Signal("EMA50 지지", "long"), Signal("EMA200 하향 이탈", "short"), Signal("존 1~2 지지 중", "long")]
    drop = [Signal("정배열 진입 · 이력 0단계", "long"), Signal("정배열 유지 중 · 이력 2단계", "long"),
            Signal("역배열 진입", "short"), Signal("역배열 유지 중", "short"),
            Signal("정배열 종료", "reference"), Signal("⚠ 오늘 EMA 이탈 (위험)", "reference")]
    given = {0: drop + keep, 1: drop}
    assert tr.drop_trend_signals(given) == {0: keep, 1: []} and len(given[1]) == 6


# --- 고정 일봉 + API
def test_no_future_reference(frozen_daily_data, seed_snapshot_db):
    df, _signals, _markers = dashboard._get_base_data(True)
    lines = dashboard.lines_store.list_lines(dashboard.SYMBOL, dashboard.INTERVAL, read_only=True)
    full = tr.compute_risk(df, lines)
    assert {r.level for r in full["long"]} == {r.level for r in full["short"]} == {0, 1, 2, 3}
    for cut in (15, 300, 1200, 1761):
        assert tr.compute_risk(df.iloc[:cut], lines) == {side: v[:cut] for side, v in full.items()}


def test_daily_api_has_the_new_fields(seed_snapshot_db):
    from app.main import app
    body = TestClient(app).get("/api/dashboard?refresh=true").json()
    dates = [c["date"] for c in body["candles"]]
    assert list(body["trend_by_date"]) == list(body["risk_by_date"]) == dates
    assert set(body["trend_by_date"].values()) == {"정배열", "역배열", "없음"}
    for date, day in body["signals"].items():
        for s in day:
            assert not s["text"].startswith(tr.TREND_SIGNAL_PREFIXES)
            if s["risk"] is None:
                assert s["direction"] == "reference"
                continue
            side = s["risk"]["side"]
            assert {k: s["risk"][k] for k in ("level", "stage", "conditions")} == body["risk_by_date"][date][side]
            if s["direction"] == "reference":
                assert s["risk"]["level"] >= 2 and f" - {tr.SIDE_LABEL_KR[side]} {s['risk']['stage']} (" in s["text"]
            else:
                assert s["direction"] == side and (s["risk"]["level"] < 3 or s["text"].startswith("투매 소진"))


def test_weekly_api_schema_has_no_daily_only_fields(weekly_offline):
    from app.main import app
    body = TestClient(app).get("/api/dashboard/weekly?refresh=true").json()
    assert set(body) == {"candles", "date_range", "signals", "divergence_markers", "manual_lines"}
    assert body["signals"] and all("risk" not in s for v in body["signals"].values() for s in v)
