"""더블바텀 · 더블탑 표시(double_pattern.py) - docs/signal-redesign-spec.md 2-7b."""
import dataclasses

import pandas as pd
import pytest

import dashboard  # noqa: F401, E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import double_pattern as dp  # noqa: E402
import double_pattern_reference as reference  # noqa: E402
from golden_support import load_daily_df  # noqa: E402

SIDES = (dp.BOTTOM, dp.TOP)

# (고가, 저가, 종가) - 5행이 첫 저점 100, 6행이 가운데 고점 120(H 20), 9행이 두 번째 저점 102
LEAD = [(130, 125, 128), (128, 122, 124), (126, 118, 120), (122, 112, 114), (116, 106, 108)]
A = (110, 100, 106)
B = (120, 104, 118)
BACK = (118, 108, 110)      # 종가가 정확히 되밀림 기준
SECOND = (111, 102, 105)
BOUNCE = (114, 104, 112)    # 종가가 정확히 두 번째 저점 + H의 절반
BREAK = (125, 111, 121)
W = [A, B, BACK, (112, 105, 108), SECOND, BOUNCE, BREAK]


def frame(rows, flip=False):
    rows = [(300 - low, 300 - high, 300 - close) for high, low, close in rows] if flip else rows
    return pd.DataFrame(rows, columns=["high", "low", "close"], dtype=float)


def run(rows, flip=False):
    side = dp.TOP if flip else dp.BOTTOM
    found = dp.compute_double_patterns(frame(LEAD + rows, flip))
    return [p for p in found.completed if p.side == side], found.forming[side]


@pytest.fixture(scope="module")
def daily():
    df = load_daily_df()
    return df, df["open_time"].dt.strftime("%Y-%m-%d").tolist(), dp.compute_double_patterns(df)


def as_reference(p: dp.DoublePattern) -> dict:
    return dict(a=p.first, b=p.middle, li=p.second, z=p.day, A=p.first_price, B=p.neckline, L2=p.second_price, H=p.height)


# --- 규칙 -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("flip", [False, True])
def test_forms_then_completes(flip):
    done, forming = run(W, flip)
    p, = done
    assert (p.first, p.middle, p.second, p.day, p.height) == (5, 6, 9, 11, 20)
    assert (p.first_price, p.neckline, p.second_price) == ((200, 180, 198) if flip else (100, 120, 102))
    assert set(forming) == {10}


def test_close_on_the_neckline_is_not_a_completion():
    assert run(W[:-1] + [(125, 111, 120)])[0] == []


def test_lows_closer_than_the_minimum_gap_are_not_shown():
    assert run([A, B, BACK, SECOND, BOUNCE, BREAK]) == ([], {})


def test_second_low_too_far_from_the_first():
    high_back = [A, B, (118, 109.8, 110), (112, 109.7, 110)]                          # 한도는 109 = 100 + 45%
    assert run(high_back + [(112, 109.5, 110), BREAK])[0] == []
    assert len(run(high_back + [(112, 109, 110), BREAK])[0]) == 1
    assert run([A, B, BACK, (112, 105, 108), (111, 90.9, 105), BREAK])[0] == []       # 91 아래로 내려가면 버린다


# --- 기준 코드·정답과 비교 ----------------------------------------------------------------------------------

@pytest.mark.parametrize("side", SIDES)
def test_same_as_the_reference_code(daily, side):
    df, _, found = daily
    done, forming = reference.find_double(*(df[c].tolist() for c in ("high", "low", "close")), top=side == dp.TOP)
    completed = [p for p in found.completed if p.side == side]
    assert [as_reference(p) for p in completed] == done
    assert {i: as_reference(p) for i, p in found.forming[side].items()} == forming
    reference.mark_small(done)
    small = dp.small_patterns(found.completed)
    assert [p in small for p in completed] == [p["small"] for p in done]


@pytest.mark.parametrize("side, counts", [(dp.BOTTOM, (56, 23, 281)), (dp.TOP, (44, 21, 302))])
def test_counts_on_the_fixed_data(daily, side, counts):
    _, _, found = daily
    small = dp.small_patterns(found.completed)
    assert (sum(p.side == side for p in found.completed), sum(p.side == side for p in small),
            len(found.forming[side])) == counts


def test_expected_double_bottoms(daily):
    _, days, found = daily
    done = {(days[p.first], days[p.second], days[p.day]) for p in found.completed if p.side == dp.BOTTOM}
    assert {
        ("2023-09-25", "2023-10-11", "2023-10-19"), ("2024-05-01", "2024-05-10", "2024-05-15"),
        ("2024-08-05", "2024-09-06", "2024-09-26"), ("2024-10-03", "2024-10-10", "2024-10-14"),
        ("2025-03-11", "2025-04-07", "2025-04-22"), ("2025-06-05", "2025-06-22", "2025-07-09"),
        ("2026-03-29", "2026-04-02", "2026-04-07"), ("2026-06-05", "2026-07-01", "2026-08-19"),
        ("2026-08-01", "2026-08-14", "2026-08-19"),
    } <= done


@pytest.mark.parametrize("side", SIDES)
def test_no_lookahead(daily, side):
    """모든 날짜에서 잘라 돌려도 그날까지의 완성과 만드는 중이 같다."""
    df, _, found = daily
    prices = [df[c].tolist() for c in ("high", "low", "close")]
    completed = [p for p in found.completed if p.side == side]
    for cut in range(1, len(df)):
        done, forming = dp._find(side, *(values[:cut] for values in prices))
        assert done == [p for p in completed if p.day < cut], cut
        assert forming == {i: p for i, p in found.forming[side].items() if i < cut}, cut


# --- 문구 · 차트 선 -----------------------------------------------------------------------------------------

def test_texts():
    df = frame(LEAD + W)
    assert dp.pattern_texts(dp.compute_double_patterns(df)) == {
        10: {"long": "더블바텀 만드는 중 · 저점 100 · 완성선 120"}, 11: {"long": "더블바텀 완성 · 완성선 120"}}
    assert dp.pattern_texts(dp.compute_double_patterns(frame(LEAD + W[:-1], flip=True))) == {
        10: {"short": "더블탑 만드는 중 · 고점 200 · 완성선 180"}}


def test_text_prefers_completed_then_the_tallest():
    p = dp.DoublePattern(dp.BOTTOM, 1, 2, 3, 9, 100.0, 110.0, 101.0, 10.0)
    tall = dataclasses.replace(p, neckline=130.0, height=30.0)
    none = {dp.BOTTOM: {}, dp.TOP: {}}
    for done in ([p, tall], [tall, p]):
        assert dp.pattern_texts(dp.DoublePatterns(done, none)) == {9: {"long": "더블바텀 완성 · 완성선 130"}}
    # 만드는 중인 것이 더 커도 완성이 먼저다. 방향이 다르면 서로 상관없다
    top = dataclasses.replace(tall, side=dp.TOP)
    texts = dp.pattern_texts(dp.DoublePatterns([p], {dp.BOTTOM: {9: tall}, dp.TOP: {9: top}}))
    assert texts == {9: {"long": "더블바텀 완성 · 완성선 110", "short": "더블탑 만드는 중 · 고점 100 · 완성선 130"}}


def test_every_completed_day_says_completed(daily):
    _, days, found = daily
    texts = dp.pattern_texts(found)
    for p in found.completed:
        tallest = max((q for q in found.completed if (q.day, q.side) == (p.day, p.side)), key=lambda q: q.height)
        name = "더블바텀" if p.side == dp.BOTTOM else "더블탑"
        assert texts[p.day][p.side] == f"{name} 완성 · 완성선 {tallest.neckline:,.0f}", days[p.day]


@pytest.mark.parametrize("flip", [False, True])
def test_chart_line_points(flip):
    df = frame(LEAD + W, flip)
    days = [f"d{i}" for i in range(len(df))]
    line, = dp.chart_lines(dp.compute_double_patterns(df), df, days)
    prices = [120, 100, 120, 102, 120]    # 시작점은 고가 130인 0행이지만 가격은 완성선에서 멈춘다
    assert line["points"] == [{"date": d, "price": 300 - v if flip else v} for d, v in zip(["d0", "d5", "d6", "d9", "d11"], prices)]
    assert (line["side"], line["status"], line["small"]) == ("short" if flip else "long", "completed", False)


def test_start_point_below_the_neckline_keeps_its_own_high():
    p = dp.DoublePattern(dp.BOTTOM, 12, 14, 17, 20, 100.0, 120.0, 101.0, 20.0)
    high = [200.0, 150.0] + [110.0] * 5 + [115.0] + [110.0] * 20    # 0~1행은 10일보다 앞
    assert dp._start_point(p, high, [0.0] * 28) == (7, 115.0)


def test_forming_line_only_on_the_last_day_and_ends_at_the_last_close(daily):
    df, days, found = daily
    forming = [x for x in dp.chart_lines(found, df, days) if x["status"] == dp.FORMING]
    assert [x["side"] for x in forming] == ["short"]
    assert forming[0]["points"][-1] == {"date": "2026-10-28", "price": df["close"].iloc[-1]}
    cut = df.iloc[:-60]      # 과거에 만드는 중이던 것은 그리지 않는다
    last = len(cut) - 1
    partial = dp.compute_double_patterns(cut)
    lines = [x for x in dp.chart_lines(partial, cut, days) if x["status"] == dp.FORMING]
    assert len(lines) == sum(last in f for f in partial.forming.values())
