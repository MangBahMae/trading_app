"""
제안 존(zone_rule.py, zone_suggestions.py, docs/signal-redesign-spec.md 2-2b): 정답, 신호와 섞이지 않는 것, 저장/지우기.
"""
import logging
import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import dashboard
import feature_flags
import golden_support
import lines_store
import zone_suggestions
from app.main import app

client = TestClient(app)

# (하단, 상단, 시작, 끝)
ANSWERS = {
    "2022-12-31": [
        (18033.66, 18845.25, "2022-06-03", "2023-01-20"),
        (15356.06, 16047.15, "2022-10-30", "2023-01-20"),
    ],
    "2023-06-30": [
        (29787.29, 30218.10, "2023-03-07", "2023-07-20"),
        (27004.30, 27435.11, "2023-03-07", "2023-07-20"),
        (24876.60, 25307.41, "2023-01-11", "2023-07-20"),
    ],
    "2024-10-20": [
        (71807.29, 72998.99, "2024-02-18", "2024-11-09"),
        (64204.78, 65396.48, "2024-02-18", "2024-11-09"),
        (59106.97, 60298.67, "2024-04-03", "2024-11-09"),
        (55482.69, 56674.39, "2024-07-24", "2024-11-09"),
    ],
    "2025-12-31": [
        (105787.68, 107183.35, "2025-08-09", "2026-01-20"),
        (99847.48, 101243.15, "2025-04-28", "2026-01-20"),
        (93452.16, 94847.84, "2025-11-06", "2026-01-20"),
        (90090.20, 91485.87, "2025-02-15", "2026-01-20"),
        (83124.92, 84520.60, "2025-11-06", "2026-01-20"),
    ],
    "2026-06-30": [
        (65538.35, 67376.63, "2026-05-23", "2026-07-20"),
        (61851.00, 63689.28, "2026-01-26", "2026-07-20"),
        (57238.86, 59077.15, "2026-05-23", "2026-07-20"),
    ],
    "2026-10-28": [
        (86466.11, 87973.89, "2026-09-09", "2026-11-17"),
        (83382.50, 84890.27, "2025-11-04", "2026-11-17"),
        (79769.87, 81277.65, "2026-08-10", "2026-11-17"),
        (74129.42, 75637.19, "2026-01-26", "2026-11-17"),
        (65596.49, 67104.26, "2026-05-23", "2026-11-17"),
        (62016.25, 63524.03, "2026-01-26", "2026-11-17"),
    ],
    "2026-12-24": [
        (57852.22, 59393.70, "2026-05-23", "2027-01-13"),
        (49761.80, 51303.28, "2026-11-24", "2027-01-13"),
        (40940.56, 42399.31, "2026-11-24", "2027-01-13"),
    ],
}

LATEST = "2026-12-24"


@pytest.fixture
def until(extended_daily_data):
    """그 날짜까지의 일봉"""
    dates = extended_daily_data["open_time"].dt.strftime("%Y-%m-%d")
    return lambda date: extended_daily_data[dates <= date].reset_index(drop=True)


@pytest.fixture
def fresh_cache(monkeypatch):
    """응답 캐시를 비우고, 테스트가 끝나면 원래대로 돌린다."""
    monkeypatch.setitem(dashboard._cache, "data", None)
    monkeypatch.setitem(dashboard._cache, "computed_at", 0.0)


@pytest.fixture
def snapshot_api(fresh_cache, seed_snapshot_db):
    """고정 일봉(~2026-10-28) + 선/존 스냅샷의 /api/dashboard 응답을 받는 함수"""
    return _dashboard


def _dashboard() -> dict:
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    return response.json()


def _post(action: str, zone: dict):
    return client.post(f"/api/zone-suggestions/{action}", json=zone)


def _lines() -> list[dict]:
    return lines_store.list_lines("BTCUSDT", "1d", read_only=True)


# --------------------------------------------------------------------------- 정답
@pytest.mark.parametrize("date", ANSWERS)
def test_answers(until, date):
    zones = zone_suggestions.suggest_zones(until(date), [])
    assert len(zones) == len(ANSWERS[date])
    for zone, (bottom, top, start, end) in zip(zones, ANSWERS[date]):
        assert (zone["price2"], zone["price1"]) == pytest.approx((bottom, top), abs=0.01)
        assert (zone["time1"], zone["time2"]) == (start, end)


def test_needs_a_full_year_of_candles(until):
    assert len(until("2022-12-30")) == 364
    assert zone_suggestions.suggest_zones(until("2022-12-30"), []) == []


def test_weekly_totals(until):
    counts = [len(zone_suggestions.suggest_zones(until(day.strftime("%Y-%m-%d")), []))
              for day in pd.date_range("2022-12-31", LATEST, freq="7D")]
    assert (len(counts), sum(counts), max(counts)) == (208, 681, 7)


def test_dashboard_hides_places_already_drawn(snapshot_api):
    assert [(z["price2"], z["price1"], z["time1"], z["time2"]) for z in snapshot_api()["zone_suggestions"]] == [
        (86466.11, 87973.89, "2026-09-09", "2026-11-17"),
        (62016.25, 63524.03, "2026-01-26", "2026-11-17"),
    ]


@pytest.mark.parametrize("ratio, count", [(1.029, 2), (0.971, 2), (1.031, 3), (0.969, 3)])
def test_same_place_by_price(until, ratio, count):
    bottom, top, start, end = ANSWERS[LATEST][0]
    middle = (top + bottom) / 2 * ratio
    taken = {"time1": start, "price1": middle + 1, "time2": end, "price2": middle - 1}
    assert len(zone_suggestions.suggest_zones(until(LATEST), [taken])) == count


@pytest.mark.parametrize("ended, count", [("2026-05-22", 3), ("2026-05-23", 2)])
def test_same_place_needs_overlapping_dates(until, ended, count):
    bottom, top, _start, _end = ANSWERS[LATEST][0]
    taken = {"time1": "2026-01-01", "price1": top, "time2": ended, "price2": bottom}
    assert len(zone_suggestions.suggest_zones(until(LATEST), [taken])) == count


# --------------------------------------------------------------------------- 신호와 섞이지 않는다
def test_suggestions_are_not_signals(snapshot_api, monkeypatch):
    shown = snapshot_api()
    monkeypatch.setattr(feature_flags, "ENABLE_ZONE_SUGGESTIONS", False)
    off = snapshot_api()
    assert len(shown.pop("zone_suggestions")) == 2
    assert off.pop("zone_suggestions") is None
    assert shown == off   # signals, risk_by_date, manual_lines까지 전부


def test_only_drawn_zones_hide_suggestions(fresh_cache):
    top = _dashboard()["zone_suggestions"][0]
    dashboard.add_trend_line(top["time1"], top["price1"], top["time2"], top["price1"])
    dashboard.add_horizontal_line(top["price1"])
    assert top in _dashboard()["zone_suggestions"]


def test_failure_keeps_the_chart(snapshot_api, monkeypatch, caplog):
    before = snapshot_api()

    def broken(*_args):
        raise RuntimeError("계산 실패")

    monkeypatch.setattr(zone_suggestions, "suggest_zones", broken)
    with caplog.at_level(logging.ERROR):
        after = snapshot_api()
    assert after == {**before, "zone_suggestions": []}
    assert "제안 존 계산 실패" in caplog.text


def test_weekly_response_has_no_suggestions(weekly_offline, seed_snapshot_db):
    response = client.get("/api/dashboard/weekly")
    assert response.status_code == 200
    assert "zone_suggestions" not in response.json()


# --------------------------------------------------------------------------- 저장 / 지우기
def test_save_makes_a_normal_zone(snapshot_api):
    before = snapshot_api()
    target, other = before["zone_suggestions"]
    lines_before = _lines()

    response = _post("save", target)
    assert response.status_code == 200
    line_id = response.json()["id"]

    assert _lines()[:-1] == lines_before
    saved = _lines()[-1]
    assert (saved["id"], saved["line_type"]) == (line_id, "zone")
    assert {key: saved[key] for key in target} == target
    after = snapshot_api()
    assert after["zone_suggestions"] == [other]
    assert any(s["ref_id"] == line_id for day in after["signals"].values() for s in day)   # 이제 신호에 쓰인다

    answers = client.get("/api/zone-suggestions/history").json()
    assert answers["lines"] == _lines()
    assert [{key: a[key] for key in (*target, "answer", "rule", "line_id")} for a in answers["answers"]] == [
        {**target, "answer": "save", "rule": zone_suggestions.RULE_VERSION, "line_id": line_id}]

    # 멀리 옮기거나 지워도 그 제안은 다시 안 나온다
    dashboard.update_zone(line_id, "2022-02-01", 20000, "2022-03-01", 19000)
    assert snapshot_api()["zone_suggestions"] == [other]
    dashboard.delete_line(line_id)
    assert snapshot_api()["zone_suggestions"] == [other]


def test_dismiss_only_hides_the_suggestion(snapshot_api):
    before = snapshot_api()
    target, other = before["zone_suggestions"]
    lines_before = _lines()
    assert _post("dismiss", target).status_code == 200
    assert _lines() == lines_before
    assert snapshot_api() == {**before, "zone_suggestions": [other]}
    [answer] = client.get("/api/zone-suggestions/history").json()["answers"]
    assert (answer["answer"], answer["line_id"]) == ("dismiss", None)


def test_save_succeeds_even_if_the_record_fails(snapshot_api, monkeypatch, caplog):
    target, other = snapshot_api()["zone_suggestions"]

    def broken(*_args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(zone_suggestions, "record_answer", broken)
    with caplog.at_level(logging.ERROR):
        response = _post("save", target)
    assert response.status_code == 200
    assert _lines()[-1]["id"] == response.json()["id"]
    assert "제안 존 저장 기록 실패" in caplog.text
    assert snapshot_api()["zone_suggestions"] == [other]   # 저장한 존과 같은 자리라 숨는다


@pytest.mark.parametrize("action", ["save", "dismiss"])
def test_rejects_top_below_bottom(action):
    zone = {"time1": "2026-01-01", "price1": 100, "time2": "2026-02-01", "price2": 200}
    assert _post(action, zone).status_code == 422
    assert not lines_store.DB_PATH.exists()


def test_reading_does_not_create_the_db(fresh_cache):
    assert _dashboard()["zone_suggestions"]
    assert client.get("/api/zone-suggestions/history").json() == {"answers": [], "lines": []}
    assert not lines_store.DB_PATH.exists()


def test_dismiss_can_be_the_first_write(fresh_cache):
    before = _dashboard()
    first = before["zone_suggestions"][0]
    assert _post("dismiss", first).status_code == 200
    after = _dashboard()
    assert first not in after["zone_suggestions"]
    assert after["signals"] == before["signals"] and after["manual_lines"] == []


def test_reading_an_old_db_does_not_change_it(snapshot_api):
    """zone_suggestion_answers 표가 없는 예전 DB"""
    before = lines_store.DB_PATH.read_bytes()
    snapshot_api()
    assert zone_suggestions.list_answers() == []
    assert lines_store.DB_PATH.read_bytes() == before
