"""
도지/망치형/역망치형의 연속 상승·하락 규칙 (docs/signal-redesign-spec.md 2-3) - candle_patterns.compute_candle_streak_signals.

숏: 전날까지 종가가 연속으로 오르고 합계 3% 이상, 바로 전날이 몸통 1.5% 이상 양봉. 롱은 반대. 오늘 캔들은 연속에 넣지 않는다.
"""
import pandas as pd
import pytest

import candle_patterns  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)


def _df(rows):
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=len(rows), tz="UTC"),
        "open": [float(r[0]) for r in rows], "high": [float(r[1]) for r in rows],
        "low": [float(r[2]) for r in rows], "close": [float(r[3]) for r in rows], "volume": [100.0] * len(rows),
    })


def candle(open_, close):
    """꼬리 없는 몸통 캔들 - 모양(도지류)이 아니다."""
    return open_, max(open_, close), min(open_, close), close


def doji(c):
    return c - 0.5, c + 10, c - 10, c


def hammer(c):
    return c - 1, c, c - 20, c


def inverted(c):
    return c + 1, c + 20, c, c


def run(rows, **kw):
    out = candle_patterns.compute_candle_streak_signals(_df(rows), **kw)
    assert all(len(v) <= 1 and all(s.next_bar is False for s in v) for v in out.values())
    return {i: (v[0].text, v[0].direction) for i, v in out.items() if v}


BASE = candle(1010, 1000)                       # 연속이 시작되기 직전 종가 1000
UP = [candle(1000, 1015), candle(1015, 1039)]   # 합계 +3.9%, 전날 몸통 +2.4%
DOWN = [candle(1000, 975), candle(975, 930)]    # 합계 -7.0%
AFTER_UP, AFTER_DOWN = [BASE, *UP], [BASE, *DOWN]


def last(before, today):
    return run([*before, today]).get(len(before))


def test_constants():
    assert (candle_patterns.STREAK_MIN_MOVE, candle_patterns.STREAK_MIN_PREV_BODY) == (0.03, 0.015)


@pytest.mark.parametrize(("before", "today", "expected"), [
    (AFTER_UP, doji(1039), ("3.9% 상승 뒤 도지", "short")),
    (AFTER_UP, hammer(1039), ("3.9% 상승 뒤 망치형", "short")),
    (AFTER_UP, inverted(1039), ("3.9% 상승 뒤 역망치형", "short")),
    (AFTER_DOWN, doji(930), ("7.0% 하락 뒤 도지", "long")),
    (AFTER_DOWN, hammer(930), ("7.0% 하락 뒤 망치형", "long")),
    (AFTER_DOWN, inverted(930), ("7.0% 하락 뒤 역망치형", "long")),
    (AFTER_UP, candle(1039, 1060), None),        # 모양 아님
])
def test_rule_table(before, today, expected):
    assert last(before, today) == expected


def test_total_boundary_is_inclusive():
    assert last([BASE, candle(1000, 1030)], doji(1030)) == ("3.0% 상승 뒤 도지", "short")
    assert last([BASE, candle(1000, 1029.9)], doji(1030)) is None
    assert last([BASE, candle(1000, 970)], doji(970)) == ("3.0% 하락 뒤 도지", "long")
    assert last([BASE, candle(1000, 970.1)], doji(970)) is None


def test_only_the_body_of_the_previous_day_counts():
    big_then_small = [BASE, candle(1000, 1040), candle(1040, 1050)]                 # 구간 안에 4% 양봉이 있어도 전날은 1.0%
    assert last(big_then_small, doji(1050)) is None
    small = [candle(1000 + 10 * i, 1010 + 10 * i) for i in range(5)]
    assert last([BASE, *small, candle(1050, 1065.75)], doji(1065)) == ("6.6% 상승 뒤 도지", "short")   # 정확히 1.5%
    assert last([BASE, *small, candle(1050, 1065.7)], doji(1065)) is None
    assert last([BASE, candle(1000, 960), candle(960, 950)], doji(950)) is None     # 롱도 같다(전날 -1.0%)


def test_previous_day_color_must_match_the_streak():
    # 갭으로 종가는 이어 올랐지만(내렸지만) 전날 캔들 색이 반대다
    assert last([BASE, candle(1000, 1030), candle(1070, 1050)], doji(1050)) is None
    assert last([BASE, candle(1000, 970), candle(930, 950)], doji(950)) is None


def test_equal_close_breaks_the_streak():
    assert last([BASE, *UP, candle(1030, 1039)], doji(1039)) is None                   # 전날 종가가 그 전날과 같다
    # 같은 종가 뒤부터 새로 센다: 1039 -> 1080 = 3.9%
    assert last([BASE, *UP, candle(1030, 1039), candle(1039, 1080)], doji(1080)) == ("3.9% 상승 뒤 도지", "short")


def test_an_opposite_day_restarts_the_streak():
    assert last([*AFTER_UP, candle(1039, 1035)], doji(1035)) is None
    assert last([*AFTER_UP, candle(1039, 1000)], doji(1000)) == ("3.8% 하락 뒤 도지", "long")


def test_today_is_never_part_of_the_streak():
    assert last(AFTER_UP, doji(1300)) == last(AFTER_UP, doji(900)) == ("3.9% 상승 뒤 도지", "short")
    assert last([BASE], doji(1100)) is None


def test_first_days_have_no_base_close():
    assert run([doji(1000)]) == {}
    assert run([candle(900, 1000), doji(1000)]) == {}      # 첫 캔들은 직전 종가가 없어 연속이 아니다


def test_near_zone_does_not_change_the_decision():
    zone = {"id": 1, "line_type": "zone", "time1": "2025-01-04", "price1": 1045.0, "time2": "2025-01-04", "price2": 1040.0}
    df = _df([*AFTER_UP, doji(1041), *AFTER_UP, doji(1041)])
    plain = candle_patterns.compute_candle_streak_signals(df)
    flagged = candle_patterns.compute_candle_streak_signals(df, zones=[zone])
    assert [flagged[i][0].near_zone for i in (3, 7)] == [True, False]
    assert plain[3][0].near_zone is None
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
    full = candle_patterns.compute_candle_streak_signals(frozen_daily_data)
    for i, sigs in full.items():
        for s in sigs:
            assert s.text.split(" - ")[0].split(" ")[-1] == candle_patterns.PATTERN_LABEL_KR[shapes[i]]
    for cut in (15, 300, 700, 1200, 1761):
        assert candle_patterns.compute_candle_streak_signals(frozen_daily_data.iloc[:cut]) == {i: full[i] for i in range(cut)}


def test_frozen_daily_matches_the_agreed_answer(frozen_daily_data):
    """사용자와 확인한 정답(위험 단계 적용 전): 롱 47개, 숏 61개, 2026-09-01 이후는 아래 날짜뿐."""
    days = frozen_daily_data["open_time"].dt.strftime("%Y-%m-%d").tolist()
    out = [(days[i], s.direction) for i, v in candle_patterns.compute_candle_streak_signals(frozen_daily_data).items() for s in v]
    assert [sum(d == side for _, d in out) for side in ("long", "short")] == [47, 61]
    assert [x for x in out if x[0] >= "2026-09-01"] == [
        ("2026-09-22", "short"), ("2026-10-23", "long")]
