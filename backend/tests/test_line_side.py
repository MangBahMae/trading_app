"""
수평선/추세선/EMA50/EMA200의 "전날 쪽 / 오늘 마감한 쪽" 규칙 (docs/signal-redesign-spec.md 2-1).

- line_side.classify_line_sides: 규칙 자체
- manual_lines.compute_line_side_signals / sr_touch.compute_ema_side_signals: 문구, 방향, 대상
- pipeline.panel_signals_by_date / dashboard: 패널에 옛 문구가 남지 않고 선·EMA 외 신호는 그대로인지
"""
import re
from collections import Counter

import pandas as pd
import pytest

import dashboard  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import ema20_first_touch  # noqa: E402
import rsi2_dip  # noqa: E402
import volume_breakout  # noqa: E402
import ema50_breakout  # noqa: E402
import feature_flags  # noqa: E402
import line_side  # noqa: E402
import ma_regime  # noqa: E402
import manual_lines  # noqa: E402
import pipeline  # noqa: E402
import sr_touch  # noqa: E402


def _df(rows):
    """rows: [(low, high, close), ...]"""
    return pd.DataFrame({
        "open_time": pd.date_range("2024-01-01", periods=len(rows), tz="UTC"),
        "low": [float(r[0]) for r in rows], "high": [float(r[1]) for r in rows], "close": [float(r[2]) for r in rows],
    })


def _events(rows, levels=100.0):
    return line_side.classify_line_sides(_df(rows), levels if isinstance(levels, list) else [levels] * len(rows))


HLINE = {"id": 1, "line_type": "horizontal", "time1": None, "price1": 100.0, "time2": None, "price2": None,
         "created_at": "2024-02-01T00:00:00+00:00"}
TREND = {"id": 2, "line_type": "trend", "time1": "2024-01-02", "price1": 100.0, "time2": "2024-01-04", "price2": 120.0,
         "created_at": "2024-02-01T00:00:00+00:00"}
ZONE = {"id": 3, "line_type": "zone", "time1": "2024-01-01", "price1": 105.0, "time2": "2024-01-09", "price2": 95.0,
        "created_at": "2024-02-01T00:00:00+00:00"}


# --- 규칙 표
@pytest.mark.parametrize(("prev_close", "today", "event"), [
    (105, (99, 106, 103), "support"),
    (105, (94, 106, 95), "break_down"),
    (95, (94, 101, 97), "resistance"),
    (95, (94, 106, 105), "break_up"),
    (105, (101, 108, 104), None),      # 위에 있고 안 닿음
    (95, (92, 99, 96), None),          # 아래에 있고 안 닿음
])
def test_rule_table(prev_close, today, event):
    assert _events([(prev_close, prev_close, prev_close), today]) == [None, event]


def test_touch_has_no_tolerance_but_includes_the_exact_edge():
    assert _events([(105, 105, 105), (100.05, 106, 103)])[1] is None      # 0.05% 떨어짐 - 옛 0.1% 여유는 없다
    assert _events([(105, 105, 105), (100, 106, 103)])[1] == "support"
    assert _events([(95, 95, 95), (94, 100, 97)])[1] == "resistance"


def test_crossing_without_touching_is_still_a_break():
    assert _events([(105, 106, 105), (90, 95, 92)])[1] == "break_down"
    assert _events([(92, 95, 92), (102, 106, 105)])[1] == "break_up"


def test_every_touch_fires_and_untouched_days_after_a_break_do_not():
    rows = [(105, 105, 105), (99, 106, 103), (98, 106, 104), (94, 104, 95), (92, 97, 96), (95, 101, 98)]
    assert _events(rows) == [None, "support", "support", "break_down", None, "resistance"]


def test_close_exactly_on_the_line_keeps_the_previous_side():
    above = [(105, 105, 105), (99, 106, 100), (100, 101, 100), (94, 101, 95)]
    assert _events(above) == [None, "support", "support", "break_down"]
    below = [(95, 95, 95), (94, 101, 100), (99, 106, 105)]
    assert _events(below) == [None, "resistance", "break_up"]
    # 직전 쪽을 모른 채 선 위에 정확히 마감하면 계속 모르는 상태다
    assert _events([(99, 101, 100), (99, 101, 100), (99, 106, 105), (99, 106, 104)]) == [None, None, None, "support"]


def test_previous_close_is_compared_with_the_previous_level():
    # 종가는 105 -> 107로 올랐지만 선이 100 -> 110으로 더 올라 아래로 바뀐다
    assert _events([(105, 105, 105), (104, 111, 107)], [100.0, 110.0])[1] == "break_down"
    # 전날 종가 105는 오늘 값(102)보다 위지만 전날 값(108)보다는 아래였다 -> 지지가 아니라 돌파
    assert _events([(105, 105, 105), (101, 106, 104)], [108.0, 102.0])[1] == "break_up"


def test_first_day_of_a_level_has_no_signal_and_a_gap_restarts():
    rows = [(99, 106, 105)] * 6
    assert _events(rows, [None, 100.0, 100.0, float("nan"), 100.0, 100.0]) == [None, None, "support", None, None, "support"]


# --- 수평선/추세선 신호
def test_manual_line_texts_directions_and_refs():
    df = _df([(105, 105, 105), (99, 106, 103), (94, 104, 95), (94, 101, 97), (94, 106, 105)])
    out = manual_lines.compute_line_side_signals(df, [HLINE, ZONE])
    assert [[(s.text, s.direction) for s in out[i]] for i in range(5)] == [
        [], [("수평선 100 지지", "long")], [("수평선 100 하향 이탈", "short")],
        [("수평선 100 저항", "short")], [("수평선 100 상향 돌파", "long")]]
    assert all(s.ref_id is None for v in out.values() for s in v)


def test_trend_line_is_judged_only_between_its_two_points():
    # 선 값: 01-01 없음, 01-02 100, 01-03 110, 01-04 120, 그 뒤 없음(연장했다면 01-05 130 돌파, 01-06 140 지지)
    df = _df([(90, 110, 95), (99, 106, 105), (108, 112, 109), (112, 121, 118), (125, 136, 135), (138, 146, 145)])
    out = manual_lines.compute_line_side_signals(df, [TREND])
    label = "추세선 (2024-01-02 100 → 2024-01-04 120)"
    assert [[(s.text, s.direction) for s in out[i]] for i in range(6)] == [
        [], [], [(f"{label} 하향 이탈", "short")], [(f"{label} 저항", "short")], [], []]
    assert out[3][0].ref_id == 2 and out[3][0].ref_created_at == TREND["created_at"]
    # 저장 순서가 뒤바뀐 옛 행도 기간이 같다
    flipped = {**TREND, "time1": TREND["time2"], "price1": 120.0, "time2": TREND["time1"], "price2": 100.0}
    assert [len(v) for v in manual_lines.compute_line_side_signals(df, [flipped]).values()] == [0, 0, 1, 1, 0, 0]
    # 끝점이 마지막 캔들보다 뒤(미래)면 마지막 캔들까지 판정한다: 01-05 130 돌파, 01-06 140 지지
    future = {**TREND, "time2": "2024-01-12", "price2": 200.0}
    texts = [s.text.split(") ")[1] for v in manual_lines.compute_line_side_signals(df, [future]).values() for s in v]
    assert texts == ["하향 이탈", "저항", "상향 돌파", "지지"]


def test_same_day_trend_line_has_no_signal():
    df = _df([(90, 110, 95), (99, 106, 105), (94, 106, 95), (94, 106, 105)])
    assert not any(manual_lines.compute_line_side_signals(df, [{**TREND, "time2": TREND["time1"]}]).values())


def test_old_engine_functions_still_extend_the_trend_line():
    df = _df([(90, 110, 95), (99, 106, 105), (108, 112, 109), (112, 121, 118), (125, 136, 135), (138, 146, 145)])
    events = manual_lines.compute_trend_breakout_events(df, TREND, [])
    assert ("up", 4) in [(e["direction"], e["trigger_index"]) for e in events]   # 끝 날짜(01-04) 다음 날의 돌파


# --- EMA 신호
def test_ema_signals_are_independent_and_use_only_50_and_200():
    df = _df([(105, 105, 105), (99, 106, 103), (89, 104, 95)])
    df["EMA20"], df["EMA50"], df["EMA200"] = 100.0, 100.0, [float("nan"), 90.0, 90.0]
    out = sr_touch.compute_ema_side_signals(df)
    assert [[(s.text, s.direction) for s in out[i]] for i in range(3)] == [
        [], [("EMA50 지지", "long")], [("EMA50 하향 이탈", "short"), ("EMA200 지지", "long")]]


# --- 고정 일봉 전체
@pytest.fixture(scope="module")
def daily(frozen_daily_data):
    return ma_regime.compute_ma_regime(frozen_daily_data)


def test_at_most_one_signal_per_line_per_day_and_no_future_reference(daily, snapshot_lines):
    lines = [ln for ln in snapshot_lines if ln["line_type"] != "zone"]
    full_line = manual_lines.compute_line_side_signals(daily, lines)
    full_ema = sr_touch.compute_ema_side_signals(daily)
    for i in range(len(daily)):
        assert max(Counter(s.text.split(" ")[0] for s in full_line[i] + full_ema[i]).values(), default=0) <= 1
    for cut in (300, 700, 1200, 1761):     # 뒤 캔들을 잘라도 앞 날짜의 결과가 같다
        head = daily.iloc[:cut]
        assert manual_lines.compute_line_side_signals(head, lines) == {i: full_line[i] for i in range(cut)}
        assert sr_touch.compute_ema_side_signals(head) == {i: full_ema[i] for i in range(cut)}


# --- 패널 연결
OLD_LINE_OR_EMA_TEXT = re.compile(r"근접|유지 중$|진입$|\(거부\)|회색지대|\((롱|숏)\)")
LINE_OR_EMA = ("수평선", "추세선", "EMA50 ", "EMA200 ")


@pytest.mark.parametrize("breakout_hold", [True, False])
def test_panel_swaps_only_ema_signals_and_leaves_the_cache_alone(daily, monkeypatch, breakout_hold):
    monkeypatch.setattr(feature_flags, "ENABLE_EMA50_BREAKOUT_HOLD", breakout_hold)
    base = pipeline.build_signals_by_date(daily, regime_df=daily)
    before = {i: list(v) for i, v in base.items()}
    panel = pipeline.panel_signals_by_date(daily, base)
    assert base == before
    added = [                                                           # 뒤에 이 순서로 붙는다
        ema20_first_touch.compute_first_touch_signals(daily),
        rsi2_dip.compute_dip_signals(daily),
        volume_breakout.compute_breakout_signals(daily),
    ]
    assert all(added)
    for i, day in panel.items():
        tail = [s for signals in added for s in signals.get(i, [])]
        assert day[len(day) - len(tail):] == tail
        panel[i] = day[:len(day) - len(tail)]
    is_ema = lambda s: s.text.startswith(("EMA50 ", "EMA200 "))  # noqa: E731
    # 옛 EMA 신호는 전부 LEGACY_EMA_TEXTS로 잡힌다(문구가 바뀌어 새어 나가면 실패)
    assert {s.text for v in base.values() for s in v if is_ema(s)} <= pipeline.LEGACY_EMA_TEXTS
    ema = sr_touch.compute_ema_side_signals(daily)
    if breakout_hold:
        ema = ema50_breakout.apply_breakouts(daily, ema)      # 끄면 옛 규칙 그대로
    for i in range(len(daily)):
        assert [s for s in panel[i] if not is_ema(s)] == [s for s in base[i] if not is_ema(s)]
        assert [s for s in panel[i] if is_ema(s)] == ema[i]


def test_dashboard_response_has_no_old_line_or_ema_texts(seed_snapshot_db):
    data = dashboard.get_dashboard_data(force_refresh=True)
    mine = [s for v in data["signals"].values() for s in v if s["text"].startswith(LINE_OR_EMA)]
    assert mine and not [s["text"] for s in mine if OLD_LINE_OR_EMA_TEXT.search(s["text"])]
    # EMA50을 넘은 첫날(test_ema50_breakout.py) 말고는 금지 단계로 빠진 신호만 참고이고 뒤에 이유가 붙는다(test_trend_risk.py)
    mine = [s for s in mine if not s["text"].startswith(ema50_breakout.FIRST_DAY_PREFIX)]
    counted = [s for s in mine if s["direction"] != "reference"]
    assert all(s["text"].endswith((*line_side.EVENT_LABEL_KR.values(), "EMA50 돌파 실패", "EMA50 돌파 · 3일 연속 위에서 마감")) for s in counted)
    assert {s["direction"] for s in counted} == {"long", "short"}
    assert all(s["risk"]["stage"] == "금지" for s in mine if s not in counted)
