"""더블바텀 · 더블탑 표시(double_pattern.py) - docs/signal-redesign-spec.md 2-7b."""
import pandas as pd
import pytest

import dashboard  # noqa: F401, E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import double_pattern as dp  # noqa: E402
from golden_support import load_daily_df  # noqa: E402

LEAD = [(130, 125, 128)] * 19          # 앞 19일. 20일째부터 최저가를 판정할 수 있다
A = (110, 100, 105)                    # 19행: 첫 저점 100
B = (120, 106, 118)                    # 20행: 반등 고점 120 -> H 20, 되밀림 기준 110, 실패 기준 90
BACK = (112, 104, 110)                 # 21행: 종가가 정확히 되밀림 기준
MID = (112, 105, 111)
SECOND = (111, 101, 108)


def frame(rows, flip=False):
    rows = [(300 - low, 300 - high, 300 - close) for high, low, close in rows] if flip else rows
    return pd.DataFrame(rows, columns=["high", "low", "close"], dtype=float)


def run(rows, flip=False):
    side = dp.TOP if flip else dp.BOTTOM
    return [p for p in dp.compute_double_patterns(frame(LEAD + rows, flip)) if p.side == side]


@pytest.mark.parametrize("flip", [False, True])
def test_completes_when_the_close_passes_b_and_the_lows_are_five_days_apart(flip):
    p, = run([A, B, BACK, MID, MID, SECOND, (125, 110, 120), (125, 110, 121)], flip)   # 종가 = B는 아직
    assert (p.first, p.neckline_at, p.forming, p.second, p.end, p.result) == (19, 20, 21, 24, 26, dp.COMPLETED)
    assert (p.first_price, p.neckline) == ((200, 180) if flip else (100, 120))


@pytest.mark.parametrize("flip", [False, True])
def test_lows_closer_than_five_days_end_without_a_mark(flip):
    p, = run([A, B, BACK, MID, (111, 101, 108), MID, (125, 110, 121)], flip)   # 두 번째 저점이 4일 뒤
    assert (p.second, p.result) == (23, dp.TOO_CLOSE)
    assert set(dp.pattern_texts([p])) == {21, 22, 23, 24}
    assert dp.chart_fills([p], [0.0] * 30, ["x"] * 30) == []


def test_failure_needs_a_close_below_the_limit_and_the_low_restarts_the_search():
    p, = run([A, B, BACK, (112, 85, 90)])
    assert p.result == dp.ONGOING                      # 저가만 내려가거나 종가가 기준과 같으면 실패가 아니다
    failed, again = run([A, B, BACK, (112, 85, 89), (100, 88, 99), (99, 86, 90)])
    assert (failed.end, failed.result) == (22, dp.FAILED)
    assert (again.first, again.first_price) == (22, 85)   # 실패한 날의 저가가 20일 최저가 -> 그날이 새 A


def test_not_judged_on_the_day_it_becomes_forming():
    p, = run([A, B, (112, 80, 85)][:2] + [(112, 101, 89)])   # 만드는 중이 된 날 종가가 실패 기준 아래
    assert (p.forming, p.end, p.result) == (21, 21, dp.ONGOING)


def test_rebound_must_reach_five_percent():
    assert run([A, (104.9, 101, 104), (104, 101, 102)]) == []
    assert run([A, (105, 101, 104), (104, 101, 102)])[0].forming == 21   # 정확히 5%


def test_a_moves_to_a_new_low_until_forming():
    p, = run([A, B, (112, 99, 105), (125, 104, 120), (118, 104, 111)])   # 되밀린 날이 새 최저가면 A부터 다시
    assert (p.first, p.first_price, p.neckline, p.forming) == (21, 99, 125, 23)


def test_ends_forty_days_after_a():
    p, = run([A, B, BACK] + [MID] * 40)
    assert (p.end - p.first, p.result) == (dp.MAX_DAYS, dp.EXPIRED)
    assert max(dp.pattern_texts([p])) == p.end - 1
    assert run([A, B] + [(119, 112, 115)] * 38 + [(112, 105, 109)]) == []   # 만드는 중이 되기 전에도 40일이면 버린다


def test_texts():
    done, = run([A, B, BACK, MID, MID, SECOND, (125, 110, 121)])
    texts = dp.pattern_texts([done])
    assert {i: t["long"] for i, t in texts.items()} == {
        **{i: "더블바텀 만드는 중 · 저점 100 · 완성선 120" for i in range(21, 25)}, 25: "더블바텀 완성 · 완성선 120"}
    top, = run([A, B, BACK], flip=True)
    assert dp.pattern_texts([top]) == {21: {"short": "더블탑 만드는 중 · 고점 200 · 완성선 180"}}


def test_fill_starts_where_the_close_came_inside_at_most_twenty_days_before_a():
    p = dp.DoublePattern(dp.BOTTOM, 25, 26, 32, 28, 35, dp.COMPLETED, 100.0, 120.0)
    assert dp.fill_start(p, [130.0] * 22 + [120.0] + [110.0] * 20) == 23   # 종가 = 완성선은 아직 바깥
    assert dp.fill_start(p, [110.0] * 40) == 5
    top = dp.DoublePattern(dp.TOP, 25, 26, 32, 28, 35, dp.COMPLETED, 140.0, 120.0)
    assert dp.fill_start(top, [110.0] * 22 + [130.0] * 20) == 22


def test_completed_days_on_the_fixed_data():
    df = load_daily_df()
    days = df["open_time"].dt.strftime("%Y-%m-%d").tolist()
    done = {side: [days[p.end] for p in dp.compute_double_patterns(df) if (p.side, p.result) == (side, dp.COMPLETED)]
            for side in (dp.BOTTOM, dp.TOP)}
    assert done == {
        "long": ["2022-05-30", "2023-03-17", "2023-06-20", "2024-05-20", "2025-01-17", "2025-07-09", "2025-12-03",
                 "2026-03-04", "2026-06-13"],
        "short": ["2022-02-17", "2022-06-10", "2022-11-09", "2023-02-24", "2023-05-12", "2023-07-24", "2024-06-14",
                  "2024-08-02", "2025-11-04", "2026-10-08"],
    }


def test_no_lookahead():
    df = load_daily_df()
    full = dp.pattern_texts(dp.compute_double_patterns(df))
    for cut in range(300, len(df), 97):
        partial = dp.pattern_texts(dp.compute_double_patterns(df.iloc[:cut]))
        assert partial == {i: t for i, t in full.items() if i < cut}
