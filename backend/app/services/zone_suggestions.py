"""
제안 존 (docs/signal-redesign-spec.md 2-2b). zone_rule이 그은 존 가운데 지금 볼 만한 것만 골라 일봉 차트에 흐리게 보여준다. 신호가 아니다.

사용자가 저장하면 직접 그린 존과 똑같은 존이 되고, 그때부터 신호와 위험 단계에 쓰인다.
저장하거나 지운 제안은 도형 DB(manual_lines.db)의 zone_suggestion_answers 표에 남긴다. 같은 자리에 다시 보여주지 않는 데 쓰고,
나중에 규칙을 고칠 때 예시로도 쓴다.
"""
from contextlib import closing
from datetime import datetime, timezone
import sqlite3

import numpy as np
import pandas as pd

import lines_store
from zone_rule import find_zones

RULE_VERSION = "v3"     # zone_rule의 숫자나 계산을 바꾸면 올린다
WINDOW_BARS = 365       # 최근 1년 화면 하나에 긋는다
MAX_DISTANCE = 0.25     # 존의 가운데 가격이 마지막 종가에서 이보다 멀면 숨긴다
MAX_IDLE_BARS = 180     # 이보다 오래 가격이 안 닿은 존은 숨긴다
EXTEND_DAYS = 20        # 끝 날짜 = 마지막 캔들 + 20일. 기본 화면의 오른쪽 여백(23~25봉) 안이라 꼭지점이 보인다
SAME_PLACE = 0.03       # 기간이 겹치고 가운데 가격 차이가 이 안이면 같은 자리

_ANSWERS = """
CREATE TABLE IF NOT EXISTS zone_suggestion_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    answer TEXT NOT NULL CHECK (answer IN ('save', 'dismiss')),
    rule TEXT NOT NULL,        -- RULE_VERSION
    time1 TEXT NOT NULL,       -- 제안했던 모양 그대로 (lines의 존과 같은 뜻: price1=상단, price2=하단)
    price1 REAL NOT NULL,
    time2 TEXT NOT NULL,
    price2 REAL NOT NULL,
    line_id INTEGER,           -- 저장해서 생긴 lines.id. 나중에 고친 모양과 비교할 때 쓴다
    created_at TEXT NOT NULL
)
"""


def suggest_zones(df: pd.DataFrame, taken: list[dict]) -> list[dict]:
    """df: 마감된 일봉(오름차순). taken: 이미 그린 존과 답한 제안. 반환: [{time1, price1(상단), time2, price2(하단)}], 비싼 존부터."""
    view = df.tail(WINDOW_BARS)
    if len(view) < WINDOW_BARS:
        return []
    low, high, last_close = view["low"].to_numpy(), view["high"].to_numpy(), view["close"].iloc[-1]
    dates = view["open_time"].dt.strftime("%Y-%m-%d").tolist()
    end = (view["open_time"].iloc[-1] + pd.Timedelta(days=EXTEND_DAYS)).strftime("%Y-%m-%d")
    shown = []
    for zone in find_zones(view["open"], high, low, view["close"]):   # 센 존부터
        top, bottom = zone["top"], zone["bottom"]
        touched = np.flatnonzero((low <= top) & (high >= bottom))
        if abs((top + bottom) / 2 / last_close - 1) > MAX_DISTANCE:
            continue
        if not len(touched) or WINDOW_BARS - 1 - touched[-1] > MAX_IDLE_BARS:
            continue
        suggestion = {"time1": dates[zone["start"]], "price1": round(top, 2), "time2": end, "price2": round(bottom, 2)}
        if not any(_same_place(suggestion, other) for other in [*taken, *shown]):
            shown.append(suggestion)
    return sorted(shown, key=lambda z: -z["price1"])


def _same_place(a: dict, b: dict) -> bool:
    if a["time1"] > b["time2"] or b["time1"] > a["time2"]:
        return False
    if a["price2"] <= b["price1"] and b["price2"] <= a["price1"]:
        return True
    lower, upper = sorted((a["price1"] + a["price2"], b["price1"] + b["price2"]))
    return upper / lower - 1 <= SAME_PLACE


def list_answers() -> list[dict]:
    """차트를 열기만 해서는 DB를 만들거나 바꾸지 않게 읽기 전용으로 연다."""
    if not lines_store.DB_PATH.is_file():
        return []
    with closing(sqlite3.connect(lines_store.DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'zone_suggestion_answers'").fetchone():
            return []
        return [dict(row) for row in conn.execute("SELECT * FROM zone_suggestion_answers ORDER BY id")]


def record_answer(answer: str, zone: dict, line_id: int | None = None) -> None:
    with closing(lines_store._connect()) as conn, conn:   # lines 표가 없는 새 DB면 같이 만들어야 차트 조회가 안 깨진다
        conn.execute(_ANSWERS)
        conn.execute(
            "INSERT INTO zone_suggestion_answers (answer, rule, time1, price1, time2, price2, line_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (answer, RULE_VERSION, zone["time1"], zone["price1"], zone["time2"], zone["price2"], line_id,
             datetime.now(timezone.utc).isoformat()),
        )
