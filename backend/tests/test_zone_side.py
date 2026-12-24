"""
존의 "들어오기 전 쪽 / 오늘 마감한 쪽" 규칙 (docs/signal-redesign-spec.md 2-2) - zone_signals.compute_zone_side_signals.

존: 상단 110, 하단 100. 캔들은 (저가, 고가, 종가). 날짜는 2025-01-01부터 하루씩.
"""
import pandas as pd
import pytest

import dashboard  # noqa: E402  (conftest가 services 경로를 sys.path에 넣어 둔다)
import zone_signals  # noqa: E402

CREATED = "2026-10-06T01:09:20+00:00"
ABOVE = (118, 121, 120)
BELOW = (89, 92, 90)
INSIDE = (104, 106, 105)


def _df(rows):
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=len(rows), tz="UTC"),
        "low": [float(r[0]) for r in rows], "high": [float(r[1]) for r in rows], "close": [float(r[2]) for r in rows],
    })


def _zone(time1="2025-01-02", time2="2025-12-31", zone_id=7):
    return {"id": zone_id, "line_type": "zone", "time1": time1, "price1": 110.0, "time2": time2, "price2": 100.0,
            "created_at": CREATED}


def _run(rows, **kw):
    """날짜별 이벤트 문구(존 이름 제외). 신호 없는 날은 None."""
    out = zone_signals.compute_zone_side_signals(_df(rows), [_zone(**kw)])
    assert all(len(v) <= 1 for v in out.values())
    return [v[0].text.removeprefix("존 100~110 ") if v else None for v in out.values()]


@pytest.mark.parametrize(("prev", "today", "text"), [
    (ABOVE, (108, 116, 112), "지지"),
    (ABOVE, (95, 116, 97), "하향 이탈"),
    (BELOW, (94, 102, 98), "저항"),
    (BELOW, (94, 114, 112), "상향 돌파"),
    (ABOVE, (104, 116, 105), "지지 중"),
    (BELOW, (94, 106, 105), "저항 중"),
    (ABOVE, (111, 116, 112), None),     # 안 닿고 같은 쪽
    (BELOW, (94, 99, 98), None),
    (ABOVE, (85, 95, 90), "하향 이탈"),  # 안 닿고 반대쪽으로 건너뜀
    (BELOW, (115, 125, 120), "상향 돌파"),
])
def test_rule_table(prev, today, text):
    assert _run([prev, today]) == [None, text]


def test_boundaries_count_as_touch_and_as_inside():
    assert _run([ABOVE, (110, 116, 112)])[1] == "지지"
    assert _run([BELOW, (94, 100, 98)])[1] == "저항"
    assert _run([ABOVE, (108, 116, 110)])[1] == "지지 중"
    assert _run([BELOW, (94, 102, 100)])[1] == "저항 중"


@pytest.mark.parametrize(("before", "leave", "text"), [
    (ABOVE, (108, 116, 112), "지지"), (ABOVE, (95, 106, 97), "하향 이탈"),
    (BELOW, (95, 106, 97), "저항"), (BELOW, (108, 116, 112), "상향 돌파"),
    (ABOVE, (112, 116, 114), "지지"), (BELOW, (112, 116, 114), "상향 돌파"),   # 존에 안 닿고 갭으로 나온 날
])
def test_side_is_remembered_while_staying_inside(before, leave, text):
    assert _run([before, INSIDE, INSIDE, INSIDE, leave]) == [None, *["지지 중" if before == ABOVE else "저항 중"] * 3, text]


def test_side_is_updated_after_leaving_and_every_touch_fires():
    rows = [ABOVE, INSIDE, (95, 106, 97), (94, 102, 98), INSIDE, (94, 104, 96), BELOW, (94, 114, 112), (108, 116, 113)]
    assert _run(rows) == [None, "지지 중", "하향 이탈", "저항", "저항 중", "저항", None, "상향 돌파", "지지"]


def test_first_day_uses_only_the_previous_close():
    leave_up, leave_down = (108, 116, 112), (95, 106, 97)
    # 전날 종가가 존 안이면 그 앞이 위였어도 모르는 쪽 -> 나올 때 돌파/이탈
    assert _run([ABOVE, INSIDE, leave_up], time1="2025-01-03") == [None, None, "상향 돌파"]
    assert _run([BELOW, INSIDE, leave_down], time1="2025-01-03") == [None, None, "하향 이탈"]
    assert _run([ABOVE, INSIDE, INSIDE, leave_up], time1="2025-01-03") == [None, None, "지지 중", "상향 돌파"]
    # 전날 종가가 존 밖이면 그 쪽
    assert _run([INSIDE, ABOVE, leave_up], time1="2025-01-03") == [None, None, "지지"]


def test_inside_days_look_back_before_the_window_for_the_last_outside_close():
    # 존을 그린 기간(01-04부터)보다 앞의 캔들까지 거슬러, 마지막으로 존 밖에서 마감한 쪽을 본다
    assert _run([ABOVE, INSIDE, INSIDE, INSIDE], time1="2025-01-04")[3] == "지지 중"
    assert _run([ABOVE, BELOW, INSIDE, INSIDE], time1="2025-01-04")[3] == "저항 중"
    # 밖에서 마감한 적이 없으면 신호가 없다
    assert _run([INSIDE] * 4, time1="2025-01-02") == [None] * 4


def test_without_a_previous_candle_the_first_day_is_silent():
    assert _run([(108, 116, 112), (108, 116, 113)], time1="2024-12-01") == [None, "지지"]
    assert _run([INSIDE, (108, 116, 112)], time1="2024-12-01") == [None, "상향 돌파"]


def test_window_is_inclusive_and_silent_after_time2():
    touch = (108, 116, 112)
    assert _run([ABOVE] + [touch] * 5, time1="2025-01-03", time2="2025-01-05") == [None, None, "지지", "지지", "지지", None]
    # 존 안에서 기간이 끝나면 다음 날 나와도 신호가 없다
    assert _run([ABOVE, INSIDE, touch], time2="2025-01-02") == [None, "지지 중", None]


def test_directions_fields_and_other_line_types():
    hline = {"id": 1, "line_type": "horizontal", "price1": 105.0, "time1": None, "time2": None, "price2": None,
             "created_at": CREATED}
    rows = [ABOVE, (108, 116, 112), INSIDE, (95, 106, 97), (94, 102, 98), (94, 114, 112)]
    out = zone_signals.compute_zone_side_signals(_df(rows), [hline, _zone(zone_id=1), _zone(zone_id=2)])
    assert [[s.ref_id for s in v] for v in out.values()] == [[]] + [[1, 2]] * 5
    assert [(out[i][0].text, out[i][0].direction) for i in range(1, 6)] == [
        ("존 100~110 지지", "long"), ("존 100~110 지지 중", "long"), ("존 100~110 하향 이탈", "short"),
        ("존 100~110 저항", "short"), ("존 100~110 상향 돌파", "long")]
    s = out[1][0]
    assert (s.source, s.tier, s.evidence, s.ref_created_at) == ("zone", None, (), CREATED)


def test_no_future_reference_on_the_fixed_daily_data(frozen_daily_data, snapshot_lines):
    full = zone_signals.compute_zone_side_signals(frozen_daily_data, snapshot_lines)
    assert any(full.values())
    for cut in range(1600, len(frozen_daily_data), 20):
        head = zone_signals.compute_zone_side_signals(frozen_daily_data.iloc[:cut], snapshot_lines)
        assert head == {i: full[i] for i in range(cut)}


def test_panel_uses_the_new_zone_texts(seed_snapshot_db):
    data = dashboard.get_dashboard_data(force_refresh=True)
    zone = [s for v in data["signals"].values() for s in v if s["source"] == "zone"]
    assert {s["text"].split(" ", 2)[2] for s in zone} == {"지지", "저항", "상향 돌파", "하향 이탈", "지지 중", "저항 중"}


def test_frozen_daily_matches_the_agreed_inside_days(frozen_daily_data, snapshot_lines):
    """사용자와 확인한 정답: 존 81,181~82,278 안에서 마감한 날의 방향."""
    zone = [ln for ln in snapshot_lines if ln["id"] == 28]
    days = {"지지 중": [], "저항 중": []}
    for i, v in zone_signals.compute_zone_side_signals(frozen_daily_data, zone).items():
        for s in v:
            if s.text.endswith(" 중"):
                assert s.text.startswith("존 81,181~82,278 ") and s.direction == ("long" if "지지" in s.text else "short")
                days[s.text.split(" ", 2)[2]].append(frozen_daily_data["open_time"].iloc[i].strftime("%m-%d"))
    assert days == {
        "지지 중": ["10-08", "10-12", "10-14", "10-15", "10-16", "10-17", "10-18", "10-19", "10-22", "10-23"],
        "저항 중": ["09-03", "09-19", "10-28"]}
