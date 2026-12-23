"""
도지/망치형/역망치형의 최근 20일 위치 규칙 (docs/signal-redesign-spec.md 2-3) - candle_patterns.compute_candle_range_signals.

기본 배경: 고가 1100 / 저가 1000인 캔들 19개(몸통이 커서 모양 없음) + 마지막 캔들. 20일 범위가 1000~1100이라 종가 1025 = 위치 0.25.
"""
import pandas as pd
import pytest

import candle_patterns  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)

BULL = (1035, 1100, 1000, 1065)   # 몸통 2.9% - 장대봉 아님, 몸통비율 30%라 모양 없음(꼬리도 양쪽 다 김)
BEAR = (1065, 1100, 1000, 1035)
FLAT = (1050, 1100, 1000, 1050)


def _df(rows):
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=len(rows), tz="UTC"),
        "open": [float(r[0]) for r in rows], "high": [float(r[1]) for r in rows],
        "low": [float(r[2]) for r in rows], "close": [float(r[3]) for r in rows], "volume": [100.0] * len(rows),
    })


def doji(c):
    return c - 0.5, c + 10, c - 10, c


def hammer(c):
    return c - 1, c, c - 20, c


def inverted(c):
    return c + 1, c + 20, c, c


def run(rows, **kw):
    out = candle_patterns.compute_candle_range_signals(_df(rows), **kw)
    assert all(len(v) <= 1 and all(s.next_bar is False for s in v) for v in out.values())
    return {i: (v[0].text, v[0].direction) for i, v in out.items() if v}


def last(today, prev=BULL, days=19):
    return run([BULL] * (days - 1) + [prev, today]).get(days)


def test_constants():
    assert (candle_patterns.RANGE_LOOKBACK_DAYS, candle_patterns.RANGE_LOW_MAX, candle_patterns.RANGE_HIGH_MIN) == (20, 0.25, 0.75)


@pytest.mark.parametrize(("today", "prev", "expected"), [
    (doji(1015), BULL, ("저점 부근 도지", "long")),
    (hammer(1022), BULL, ("저점 부근 망치형", "long")),
    (inverted(1015), BEAR, ("저점 부근 역망치형", "long")),
    (doji(1085), BEAR, ("고점 부근 도지", "short")),        # 고점 부근이면 직전이 음봉이어도 숏
    (hammer(1085), BULL, ("고점 부근 망치형", "short")),
    (doji(1050), BEAR, ("음봉 뒤 도지", "long")),
    (doji(1050), BULL, ("양봉 뒤 도지", "short")),
    (hammer(1050), BEAR, ("음봉 뒤 망치형", "long")),
    (inverted(1050), BULL, ("양봉 뒤 역망치형", "short")),
    (doji(1050), FLAT, None),                                # 직전 시가 == 종가
    (BEAR, BEAR, None),                                      # 모양 아님
])
def test_position_table(today, prev, expected):
    assert last(today, prev) == expected


def test_boundaries_are_inclusive():
    assert last(doji(1025), BULL)[0] == "저점 부근 도지"      # 정확히 0.25
    assert last(doji(1025.1), BULL)[0] == "양봉 뒤 도지"
    assert last(doji(1075), BEAR)[0] == "고점 부근 도지"      # 정확히 0.75
    assert last(doji(1074.9), BEAR)[0] == "음봉 뒤 도지"


def test_needs_twenty_days_including_today():
    assert last(doji(1015), days=18) is None                  # 오늘 포함 19일
    assert last(doji(1015), days=19) is not None              # 오늘 포함 20일


def test_window_includes_today_and_drops_the_21st_day():
    # 오늘 저가 900이 범위에 들어간다: (1010-900)/(1100-900)=0.55 -> 가운데
    assert last((1009, 1110, 900, 1010), BULL) == ("양봉 뒤 도지", "short")
    # 21일째(가장 오래된 날)의 고가 5000은 빠진다. 남아 있었다면 저점 부근이 됐다
    spike = (1035, 5000, 1000, 1065)
    assert run([spike] + [BULL] * 19 + [doji(1085)])[20] == ("고점 부근 도지", "short")
    assert run([BULL, spike] + [BULL] * 18 + [doji(1085)])[20] == ("저점 부근 도지", "long")


def test_flat_range_gives_nothing():
    assert run([(1000, 1000, 1000, 1000)] * 25) == {}
    assert candle_patterns.classify_range_position(_df([(1000, 1000, 1000, 1000)] * 25)) == [None] * 25


def test_only_the_day_of_the_shape_is_marked():
    assert run([BULL] * 19 + [doji(1085), BULL, BEAR]) == {19: ("고점 부근 도지", "short")}


# --- 장대봉/급등락은 여기서 보지 않는다 (위험 단계가 센다 - test_trend_risk.py)
BIG_BEAR = (1070, 1100, 1000, 1030)   # -3.7%
BIG_BULL = (1030, 1100, 1000, 1070)   # +3.9%


def test_big_candles_no_longer_change_the_candle_signal():
    base = [BULL] * 18
    assert run(base + [BIG_BEAR, doji(1015)])[19] == ("저점 부근 도지", "long")
    assert run(base + [BIG_BULL, doji(1085)])[19] == ("고점 부근 도지", "short")


def test_near_zone_does_not_change_the_decision():
    zone = {"id": 1, "line_type": "zone", "time1": "2025-01-20", "price1": 1090.0, "time2": "2025-01-20", "price2": 1080.0}
    df = _df([BULL] * 19 + [doji(1085), doji(1085)])
    plain = candle_patterns.compute_candle_range_signals(df)
    flagged = candle_patterns.compute_candle_range_signals(df, zones=[zone])
    assert [flagged[i][0].near_zone for i in (19, 20)] == [True, False]
    assert plain[19][0].near_zone is None
    assert {i: [s._replace(near_zone=None) for s in v] for i, v in flagged.items()} == plain


# --- 고정 일봉 전체
def test_opposite_move_causes_match_the_original_invalidation_rule(frozen_daily_data):
    """옛 함수가 무효로 만든(또는 안 만든) 날과 원인이 opposite_move_causes와 똑같아야 한다."""
    causes = {side: candle_patterns.opposite_move_causes(frozen_daily_data, side) for side in ("long", "short")}
    checked = []
    for i, sigs in candle_patterns.compute_candle_pattern_signals(frozen_daily_data).items():
        for s in sigs:
            if "고점/저점 아님" in s.text:
                continue
            side = "long" if s.direction == "long" or "롱 무효" in s.text else "short"
            checked.append((s.text.split("무효 (")[1].split(")")[0] if "무효 (" in s.text else None, causes[side][i]))
    assert len(checked) > 200 and all(a == b for a, b in checked)
    assert any(a and "음봉" in a for a, _ in checked) and any(a and "양봉" in a for a, _ in checked)


def test_shapes_are_unchanged_and_no_future_reference(frozen_daily_data):
    shapes = candle_patterns.compute_candle_shape(frozen_daily_data)["shape"].tolist()
    full = candle_patterns.compute_candle_range_signals(frozen_daily_data)
    for i, sigs in full.items():
        for s in sigs:
            assert s.text.split(" - ")[0].split(" ")[-1] == candle_patterns.PATTERN_LABEL_KR[shapes[i]]
    for cut in (15, 300, 700, 1200, 1761):
        assert candle_patterns.compute_candle_range_signals(frozen_daily_data.iloc[:cut]) == {i: full[i] for i in range(cut)}
