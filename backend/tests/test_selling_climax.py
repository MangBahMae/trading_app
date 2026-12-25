"""일봉 패널의 투매 소진(selling_climax.py) - docs/signal-redesign-spec.md 2-5b."""
import pandas as pd
import pytest

import dashboard  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import pipeline  # noqa: E402
import selling_climax  # noqa: E402

CALM = (1000, 1001, 100)


def run(rows):
    """rows: [(시가, 종가, 거래량), ...]"""
    df = pd.DataFrame({"open": [float(r[0]) for r in rows], "close": [float(r[1]) for r in rows],
                       "low": [float(min(r[:2])) for r in rows], "volume": [float(r[2]) for r in rows]})
    return {i: [(s.text, s.direction) for s in v] for i, v in selling_climax.compute_selling_climax_signals(df).items()}


@pytest.mark.parametrize(("prev", "today", "hit"), [
    ((1000, 900, 500), (900, 890, 400), True),       # 오늘 음봉, 거래량 정확히 80%
    ((1000, 900, 500), (900, 910, 400), True),       # 오늘 양봉
    ((1000, 900, 500), (900, 890, 399), False),
    ((1000, 900, 500), (1000, 930, 500), True),      # 몸통 정확히 70%
    ((1000, 900, 500), (1000, 929, 500), False),
    ((1000, 900, 500), (1000, 1071, 500), False),
    ((1000, 965, 500), (965, 965, 500), True),       # 전날 몸통 정확히 3.5%
    ((1000, 966, 500), (966, 966, 500), False),
    ((1000, 1100, 500), (1100, 1100, 500), False),   # 전날 장대양봉
])
def test_conditions_and_boundaries(prev, today, hit):
    assert run([prev, today]) == ({1: [("투매 소진", "long")]} if hit else {})   # 앞 20일이 없어 배수는 빠진다


def test_volume_multiple_uses_the_twenty_days_before_the_drop():
    rows = [(1000, 1001, 99999)] + [CALM] * 20 + [(1000, 900, 600), (900, 890, 530)]   # 21일 전 거래량은 평균에 안 들어간다
    assert run(rows) == {22: [("투매 소진 · 거래량 평소의 5.3배", "long")]}


def test_consecutive_big_bears_are_left_out_of_the_average():
    # 장대음봉 3개가 이어진 뒤: 평균은 묶음이 시작되기 전 20일(100)
    drop = [(1000, 900, 700), (900, 800, 800), (800, 700, 600)]
    assert run([CALM] * 20 + drop + [(700, 695, 500)])[23] == [("투매 소진 · 거래량 평소의 5.0배", "long")]
    # 중간에 장대음봉이 아닌 날이 끼면 묶음은 거기서 끊긴다: 마지막 장대음봉 직전 20일 = 100 x 18 + 700 + 100 = 평균 130
    rows = [CALM] * 20 + [(1000, 900, 700), (900, 905, 100), (905, 800, 600), (800, 795, 520)]
    assert run(rows)[23] == [("투매 소진 · 거래량 평소의 4.0배", "long")]


def test_multiple_is_omitted_when_twenty_days_are_not_available():
    drop = [(1000, 900, 600), (900, 890, 500)]
    assert run([CALM] * 19 + drop)[20] == [("투매 소진", "long")]
    assert run([CALM] * 20 + drop)[21] == [("투매 소진 · 거래량 평소의 5.0배", "long")]


def test_low_multiple_is_not_a_condition():
    assert run([(1000, 1001, 1000)] * 20 + [(1000, 900, 100), (900, 890, 100)])[21] == [("투매 소진 · 거래량 평소의 0.1배", "long")]


def test_panel_replaces_only_the_exhaustion_long_of_the_same_day(frozen_daily_data):
    df = frozen_daily_data
    climax = selling_climax.compute_selling_climax_signals(df)
    base = pipeline.build_signals_by_date(df)
    before = {i: list(v) for i, v in base.items()}
    # 매물소진 롱 문구 상수가 실제 문구와 같은지(문구가 바뀌면 여기서 드러난다)
    exhaustion_longs = {i for i, v in base.items() for s in v if s.text.startswith("매물소진") and s.direction == "long"}
    assert {s.text for i in exhaustion_longs for s in base[i] if s.text.startswith("매물소진")} == {selling_climax.EXHAUSTION_LONG_TEXT}
    assert exhaustion_longs & set(climax) and exhaustion_longs - set(climax) and set(climax) - exhaustion_longs

    out = selling_climax.prefer_climax(base, climax)
    assert base == before
    for i in base:
        removed = [s.text for s in base[i] if s not in out[i]]
        assert removed == ([selling_climax.EXHAUSTION_LONG_TEXT] if i in exhaustion_longs & set(climax) else [])

    data = dashboard.get_dashboard_data(force_refresh=True)
    dates = df["open_time"].dt.strftime("%Y-%m-%d")
    shown = {d: [s["text"] for s in v if s["text"].startswith("투매 소진")] for d, v in data["signals"].items()}
    assert {d: v for d, v in shown.items() if v} == {dates[i]: [s.text for s in v] for i, v in climax.items()}
    assert not [d for d, v in data["signals"].items() if shown[d] and any(s["text"] == selling_climax.EXHAUSTION_LONG_TEXT for s in v)]


def test_no_future_reference(frozen_daily_data):
    full = selling_climax.compute_selling_climax_signals(frozen_daily_data)
    for cut in (300, 700, 1200, 1761):
        assert selling_climax.compute_selling_climax_signals(frozen_daily_data.iloc[:cut]) == {i: v for i, v in full.items() if i < cut}
