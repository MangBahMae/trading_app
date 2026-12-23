"""일봉 패널의 장악형 상승(bullish_engulfing.py) - 장악형 하락을 그대로 뒤집은 규칙 (docs/signal-redesign-spec.md 2-4)."""
import pandas as pd
import pytest

import bearish_engulfing  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import bullish_engulfing  # noqa: E402
import dashboard  # noqa: E402

LONG = [("장악형 상승 - 롱 신호", "long")]
EXCLUDED = [("장악형 상승 - 롱 신호 (급락 구간 - 카운트 제외)", "reference")]


def run(rows):
    """rows: [(시가, 종가), ...]"""
    df = pd.DataFrame({"open": [float(r[0]) for r in rows], "close": [float(r[1]) for r in rows]})
    return {i: [(s.text, s.direction) for s in v] for i, v in bullish_engulfing.compute_bullish_engulfing_signals(df).items()}


@pytest.mark.parametrize(("prev", "today", "hit"), [
    ((1000, 980), (980, 1003), True),        # 종가 == 전날 시가 x 1.003
    ((1000, 980), (980, 1002.9), False),
    ((1000, 980), (980.9, 1010), True),      # 시가 <= 전날 종가 x 1.001 (980.98)
    ((1000, 980), (981, 1010), False),
    ((1000, 985), (985, 1010), True),        # 몸통 정확히 1.5%
    ((1000, 985.1), (985, 1010), False),
    ((980, 1000), (980, 1010), False),       # 전날 양봉
    ((1000, 980), (980, 970), False),        # 오늘 음봉
])
def test_conditions_and_boundaries(prev, today, hit):
    assert run([prev, today]) == ({1: LONG} if hit else {})


def test_after_a_plunge_it_is_not_counted():
    # 3봉 누적 -12%(봉당 -4%) 직후 -> 제외, 조금 못 미치면 그대로
    assert run([(1000, 960), (960, 920), (920, 880), (880, 930)])[3] == EXCLUDED
    assert run([(1000, 960), (960, 920), (920, 881), (881, 930)])[3] == LONG
    # 4봉 누적 -16%: 3봉 기준(880 -> 840, -4.5%)에는 못 미쳐도 4봉 창으로 제외
    assert run([(1000, 880), (880, 885), (885, 865), (865, 840), (840, 870)])[4] == EXCLUDED
    # 급등 직후는 롱을 막지 않는다
    assert run([(1000, 1080), (1080, 1160), (1160, 1140), (1140, 1170)])[3] == LONG


def test_constants_mirror_the_bearish_rule():
    assert bullish_engulfing.PREV_BODY_MIN_PCT == bearish_engulfing.PREV_BODY_MIN_PCT
    assert bullish_engulfing.OPEN_TOLERANCE_RATIO - 1 == pytest.approx(1 - bearish_engulfing.OPEN_TOLERANCE_RATIO)
    assert bullish_engulfing.CLOSE_BREAK_RATIO - 1 == pytest.approx(1 - bearish_engulfing.CLOSE_BREAK_RATIO)


def test_no_future_reference_and_panel_connection(frozen_daily_data):
    df = frozen_daily_data
    full = bullish_engulfing.compute_bullish_engulfing_signals(df)
    for cut in (300, 700, 1200, 1761):
        assert bullish_engulfing.compute_bullish_engulfing_signals(df.iloc[:cut]) == {i: v for i, v in full.items() if i < cut}
    data = dashboard.get_dashboard_data(force_refresh=True)
    # 위험/금지로 빠진 신호는 원래 문구와 방향으로 되돌려 비교한다(위험 단계는 test_trend_risk.py)
    shown = {d: [(s["text"].split(" - 롱 ")[0] + " - 롱 신호", s["risk"]["side"]) if s["risk"] else (s["text"], s["direction"]) for s in v if s["text"].startswith("장악형 상승")] for d, v in data["signals"].items()}
    dates = df["open_time"].dt.strftime("%Y-%m-%d")
    assert {d: v for d, v in shown.items() if v} == {dates[i]: [(s.text, s.direction) for s in v] for i, v in full.items()}
    assert len(full) > 10
