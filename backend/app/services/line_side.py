"""
선 하나의 "쪽(side)" 판정 - 수평선/추세선/EMA50/EMA200이 같이 쓰는 규칙 (docs/signal-redesign-spec.md 2-1).

전날 종가가 선의 어느 쪽에 있었고, 오늘 어느 쪽에서 마감했는지만 본다:

    전날 종가   오늘                        이벤트
    선 위       선에 닿고 위에서 마감       support     (지지, 롱)
    선 위       선 아래로 마감              break_down  (하향 이탈, 숏)
    선 아래     선에 닿고 아래에서 마감     resistance  (저항, 숏)
    선 아래     선 위로 마감                break_up    (상향 돌파, 롱)

- 닿음 = 저가 <= 선 <= 고가 (여유 없음). 돌파/이탈은 닿지 않고 건너뛴 날(갭)도 종가 기준으로 인정한다.
- 전날 종가는 전날 선 값과, 오늘 종가는 오늘 선 값과 비교한다(추세선/EMA는 값이 매일 다르다).
- 종가가 선과 정확히 같은 날은 직전에 있던 쪽에 그대로 있는 것으로 본다.
- 직전 쪽을 모르는 날(추세선 시작일, EMA가 처음 계산된 날, 첫 캔들)은 신호가 없다. 선 값이 끊기면 처음부터 다시 시작한다.
- 하루에 이벤트는 최대 1개, 닿을 때마다 낸다(쉬는 기간 없음). 그날 마감까지의 값만 쓴다(미래 참조 없음).
"""
import pandas as pd

EVENT_LABEL_KR = {"support": "지지", "resistance": "저항", "break_up": "상향 돌파", "break_down": "하향 이탈"}
EVENT_DIRECTION = {"support": "long", "resistance": "short", "break_up": "long", "break_down": "short"}


def classify_line_sides(df: pd.DataFrame, level_by_day: list) -> list:
    """df: close/low/high 컬럼(오름차순), level_by_day: 행별 선 값(선이 없는 날은 None 또는 NaN).
    반환: 행별 이벤트 이름(EVENT_LABEL_KR의 키) 또는 None."""
    events = []
    side = None  # 직전 종가가 있던 쪽: "above" | "below" | None(모름)
    for close, low, high, level in zip(df["close"], df["low"], df["high"], level_by_day, strict=True):
        if level is None or pd.isna(level):
            side = None
            events.append(None)
            continue

        prev_side = side
        if close > level:
            side = "above"
        elif close < level:
            side = "below"
        # 같으면 직전 쪽 유지

        event = None
        if prev_side is not None:
            if side != prev_side:
                event = "break_up" if side == "above" else "break_down"
            elif low <= level <= high:
                event = "support" if side == "above" else "resistance"
        events.append(event)
    return events
