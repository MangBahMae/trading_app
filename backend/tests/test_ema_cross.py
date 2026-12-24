"""
골든크로스 · 데드크로스의 발생과 예고 (docs/signal-redesign-spec.md 2-6b) - ema_cross.

규칙 테스트는 EMA20/50과 종가를 직접 넣는다. 그날 필요 종가는 required_close()로 구해서, 종가가 거기서 얼마나 떨어졌는지로 정한다.
"""
from collections import Counter

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import ema_cross as ec  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import ma_regime  # noqa: E402

NAN = float("nan")
ABOVE, BELOW = (100.0, 99.0), (99.0, 100.0)   # (짧은 EMA, 긴 EMA)


def close_at(emas, move):
    """필요 종가까지의 변화율이 move가 되는 오늘 종가."""
    return ec.required_close(*emas, 20, 50) / (1 + move)


def run(*days):
    """days: ((EMA20, EMA50), 종가). 50/200은 값이 없는 것으로 둔다. 반환: 날짜별 (kind, status) 목록."""
    df = pd.DataFrame([(e20, e50, NAN, close) for (e20, e50), close in days], columns=["EMA20", "EMA50", "EMA200", "close"])
    return [[(c.kind, c.status) for c in day] for day in ec.compute_ema_crosses(df)]


FAR = 1e6   # 어느 쪽 예고도 안 뜨게 하려고 쓰는, 필요 종가에서 먼 종가 (위에 있을 때)


# --- 규칙
def test_pairs_and_constant():
    assert ec.PAIRS == ((20, 50), (50, 200)) and ec.NOTICE_MAX_MOVE == 0.05


def test_cross_is_shown_only_on_the_day_it_happens():
    low = 1.0   # 짧은 EMA가 아래일 때 골든 예고가 안 뜨는, 필요 종가보다 한참 낮은 종가
    assert run((BELOW, low), (ABOVE, FAR), (ABOVE, FAR), (BELOW, low), (BELOW, low)) == [
        [], [("golden", "crossed")], [], [("dead", "crossed")], []]


def test_no_notice_on_the_day_of_a_cross():
    near = close_at(ABOVE, -0.01)   # 데드크로스 예고 조건에 맞는 종가
    assert run((BELOW, 1.0), (ABOVE, near), (ABOVE, near)) == [[], [("golden", "crossed")], [("dead", "notice")]]


@pytest.mark.parametrize(("emas", "move", "expected"), [
    (ABOVE, -0.0501, []), (ABOVE, -0.0499, [("dead", "notice")]), (ABOVE, 0.0, [("dead", "notice")]), (ABOVE, 0.3, [("dead", "notice")]),
    (BELOW, 0.0501, []), (BELOW, 0.0499, [("golden", "notice")]), (BELOW, 0.0, [("golden", "notice")]), (BELOW, -0.3, [("golden", "notice")]),
])
def test_notice_within_five_percent_or_already_passed(emas, move, expected):
    assert run((emas, close_at(emas, move))) == [expected]


def test_equal_emas_keep_the_previous_side():
    same = (100.0, 100.0)
    assert run((ABOVE, FAR), (same, FAR), (ABOVE, FAR)) == [[], [], []]                        # 닿기만 하고 돌아옴
    assert run((ABOVE, FAR), (same, FAR), (BELOW, 1.0)) == [[], [], [("dead", "crossed")]]
    assert run((same, 100.0), (ABOVE, FAR)) == [[], []]                                        # 직전 쪽을 모르면 크로스가 아니다


def test_first_day_with_both_emas_is_not_a_cross():
    assert run(((100.0, NAN), 100.0), (ABOVE, FAR), (BELOW, 1.0)) == [[], [], [("dead", "crossed")]]


@pytest.mark.parametrize(("fast", "slow"), ec.PAIRS)
def test_required_close_makes_the_two_emas_equal(fast, slow):
    price = ec.required_close(80_000.0, 79_000.0, fast, slow)
    after = [ema + (price - ema) * 2 / (span + 1) for ema, span in ((80_000.0, fast), (79_000.0, slow))]
    assert after[0] == pytest.approx(after[1], abs=1e-6) and price < 79_000


def test_texts():
    def text(kind, move, price=63_948.4, pair=(50, 200)):
        return ec.cross_text(ec.EmaCross(*pair, kind, "notice", price, move))
    assert text("dead", -0.0154) == "데드크로스 예고 (50/200) · 내일 63,948 아래로 마감하면 발생 (-1.5%)"
    assert text("dead", 0.0035) == "데드크로스 예고 (50/200) · 내일 63,948 아래로 마감하면 발생 (지금 가격이면 발생)"
    assert text("golden", 0.0364, 83_437.5, (20, 50)) == "골든크로스 예고 (20/50) · 내일 83,438 위로 마감하면 발생 (+3.6%)"
    assert text("golden", -0.02) == "골든크로스 예고 (50/200) · 내일 63,948 위로 마감하면 발생 (지금 가격이면 발생)"
    assert ec.cross_text(ec.EmaCross(50, 200, "dead", "crossed")) == "데드크로스 발생 (50/200)"
    assert ec.cross_text(ec.EmaCross(20, 50, "golden", "crossed")) == "골든크로스 발생 (20/50)"


# --- 고정 일봉 (사용자와 확인한 정답)
@pytest.fixture(scope="module")
def frozen(frozen_daily_data):
    """(EMA가 붙은 고정 일봉, 날짜 목록, 행별 결과)"""
    df = ma_regime.compute_ma_regime(frozen_daily_data)
    return df, df["open_time"].dt.strftime("%Y-%m-%d").tolist(), ec.compute_ema_crosses(df)


def pick(rows, pair, status):
    """{행: EmaCross} - 한 조합의 발생 또는 예고."""
    return {i: c for i, day in enumerate(rows) for c in day if (c.fast, c.slow) == pair and c.status == status}


@pytest.mark.parametrize(("pair", "crossed", "notice"), [
    ((20, 50), {"golden": 15, "dead": 14}, {"golden": 30, "dead": 42}),
    ((50, 200), {"golden": 3, "dead": 2}, {"golden": 5, "dead": 5}),
])
def test_frozen_daily_counts(frozen, pair, crossed, notice):
    rows = frozen[2]
    assert Counter(c.kind for c in pick(rows, pair, "crossed").values()) == crossed
    assert Counter(c.kind for c in pick(rows, pair, "notice").values()) == notice


def test_frozen_daily_50_200_dates(frozen):
    _df, dates, rows = frozen
    assert {dates[i]: c.kind for i, c in pick(rows, (50, 200), "crossed").items()} == {
        "2023-02-18": "golden", "2023-09-24": "dead", "2023-10-03": "golden", "2025-11-17": "dead", "2026-09-12": "golden"}


@pytest.mark.parametrize("pair", ec.PAIRS)
def test_every_cross_had_a_notice_the_day_before(frozen, pair):
    rows = frozen[2]
    notices = pick(rows, pair, "notice")
    assert all(notices[i - 1].kind == c.kind for i, c in pick(rows, pair, "crossed").items())


@pytest.mark.parametrize("pair", ec.PAIRS)
def test_notice_matches_what_happens_the_next_day(frozen, pair):
    """예고가 있는 모든 날: 다음 날 종가가 필요 종가를 넘었는지 == 실제로 크로스가 났는지."""
    df, _dates, rows = frozen
    closes, crosses = df["close"].tolist(), pick(rows, pair, "crossed")
    outcomes = Counter()
    for i, notice in pick(rows, pair, "notice").items():
        if i + 1 == len(closes):
            continue   # 마지막 날의 예고는 아직 결과가 없다
        beyond = closes[i + 1] > notice.price if notice.kind == "golden" else closes[i + 1] < notice.price
        happened = i + 1 in crosses and crosses[i + 1].kind == notice.kind
        assert beyond == happened
        outcomes[happened] += 1
    assert outcomes[True] == len(crosses) and outcomes[False] > 0


def test_no_future_reference(frozen_daily_data, frozen):
    for cut in (30, 60, 250, 1000, 1415, 1716, 1761):
        assert ec.compute_ema_crosses(ma_regime.compute_ma_regime(frozen_daily_data.iloc[:cut])) == frozen[2][:cut]


# --- API
def test_daily_api_shows_crosses_apart_from_signals(seed_snapshot_db):
    from app.main import app
    body = TestClient(app).get("/api/dashboard?refresh=true").json()
    crosses = body["ema_cross_by_date"]
    assert list(crosses) == sorted(crosses) and all(crosses.values()) and len(crosses) == 116   # 발생 34일 + 예고 82일(겹치는 날 없음)
    assert crosses["2026-09-12"] == [{"kind": "golden", "status": "crossed", "price": None, "text": "골든크로스 발생 (50/200)"}]
    notice, = crosses["2026-09-11"]
    assert (notice["kind"], notice["status"]) == ("golden", "notice") and notice["price"] > 0
    assert notice["text"].startswith("골든크로스 예고 (50/200) · 내일 ")
    # 표시만 한다: 신호와 위험 조건에는 나오지 않는다
    assert not [s for v in body["signals"].values() for s in v if "크로스" in s["text"]]
    assert not [c for day in body["risk_by_date"].values() for side in day.values() for c in side["conditions"] if "크로스" in c]
