"""사용자가 보는 스캐너 발행 이력과 검증 화면의 전체 모집단을 대조한다."""
from collections import Counter

from fastapi.testclient import TestClient

from app.main import app
from app.routers import candle_validation as api


def test_report_matches_published_candidates_and_simulated_population(seed_snapshot_db):
    client = TestClient(app)
    published = client.get("/api/dashboard").json()["signals"]
    candidates = Counter(
        (day, s["direction"], s["text"], s["next_bar"])
        for day, entries in published.items() for s in entries
        if s["next_bar"] is not None and s["direction"] in ("long", "short")
    )
    response = client.get("/api/candle-validation")
    assert response.status_code == 200
    report = response.json()
    cases = report["observations"]["cases"]
    assert candidates and Counter(
        (c["day"], c["direction"], c["label"], c["next_bar"]) for c in cases
    ) == candidates
    assert Counter((t["signal_day"], t["direction"]) for t in report["trades"]["trades"]) == Counter(
        (c["day"], c["direction"]) for c in cases
    )


def test_unavailable_fixture_is_explicit(monkeypatch):
    def unavailable():
        raise FileNotFoundError()

    monkeypatch.setattr(api, "_report_bytes", unavailable)
    response = TestClient(app).get("/api/candle-validation")
    assert response.status_code == 503
    assert response.json() == {"detail": "고정 일봉 검증 자료를 확인할 수 없습니다."}
