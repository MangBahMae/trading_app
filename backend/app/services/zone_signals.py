"""
존(가격 구간 직사각형) 신호 판정.

일봉 패널은 compute_zone_side_signals()(맨 아래, docs/signal-redesign-spec.md 2-2)만 쓴다. 바로 아래에 적힌
이탈/스윕/반응 규칙(compute_zone_signals, _classify_day, sweep_direction)은 꺼 둔 2층 엔진용으로 남겨 둔 옛 규칙이다.

[옛 규칙 - 기능 1 개편 3b단계]

존: price1=상단(T), price2=하단(B), time1=시작, time2=끝 (lines_store의 line_type="zone").
일봉 확정 캔들만 쓰고, 그날 캔들(O/H/L/C)과 직전 종가(PC)만 본다(미래 참조 없음).
"존 안"은 경계 포함(B <= x <= T). 방향은 시가 기준(시가가 존 위 = 지지, 아래 = 저항).

하루에 한 존에서 최대 신호 1개, 이탈 > 반응 순으로 판정한다.

1) 이탈 (종가 마감이 넘어간 첫날만):
   - C > T and PC <= T -> 롱 "상방 이탈"
   - C < B and PC >= B -> 숏 "하방 이탈"
   (방향 부호는 수평선 돌파(manual_lines.py)와 같다: 위로 넘으면 롱, 아래로 이탈하면 숏.
    다만 수평선 돌파는 "유지 중"을 매일 내고, 존 이탈은 넘어간 첫날만 낸다.)
2) 유동성 스윕 (이탈이 아닐 때, 반응보다 먼저 판정 - 같은 날 반응 조건도 맞으면 반응 대신 스윕만 낸다):
   존의 반대쪽 끝을 꼬리로 뚫고 몸통은 되돌아온 캔들. 시가가 존 안이어도 된다.
   - 하방 스윕(롱 "지지 스윕"): L < B and C >= B and O >= B
   - 상방 스윕(숏 "저항 스윕"): H > T and C <= T and O <= T
   - first_touch_only를 적용하지 않는다 - 터치 횟수와 무관하게 매번 판정(스윕은 보통 여러 번
     테스트한 뒤에 나온다). 직전 종가도 필요 없다.
   - 두 조건이 한 캔들에서 동시에 맞으면(시가/종가가 모두 존 안이고 꼬리가 양쪽을 뚫음) 방향을
     정할 수 없으므로 스윕으로 보지 않고 아래 반응 규칙으로 넘긴다.
3) 반응 (이탈도 스윕도 아닐 때):
   - O >= T (존 위에서 시작): L <= T and C >= B -> 롱 "지지 반응"
   - O <= B (존 아래에서 시작): H >= B and C <= T -> 숏 "저항 반응"
   - B < O < T (갭으로 존 안에서 시작): PC > T면 롱 규칙, PC < B면 숏 규칙 그대로
     적용(이때 L <= T / H >= B는 시가가 존 안이라 자동 성립). PC도 존 안이면 신호 없음.
   - 종가가 존 반대편으로 완전히 넘어가면(롱인데 C < B, 숏인데 C > T) 반응이 아니라
     이탈이므로 반응 조건(C >= B / C <= T)에서 자연히 빠진다.
   - first_touch_only=True(기본, B안): 존 밖에서 시작한 반응도 직전 종가가 "같은 쪽 존 밖"
     (롱: PC > T, 숏: PC < B)일 때만 인정한다 - 이미 존에 닿아 있던 상태(직전 종가가 존
     안)에서 다시 내려오는 날을 반복해서 세지 않는다. False면(A안, 비교/참고용) 이
     조건 없이 위 조건만으로 매일 판정한다.
4) 존 안에 머무는 날(시가/종가/직전 종가 모두 존 안)은 위 규칙대로 하면 신호가 없다.

유효 기간: 캔들 날짜(UTC YYYY-MM-DD)가 time1 <= 날짜 <= time2인 캔들만 평가한다(양 끝
포함). time2 이후에는 평가하지 않는다(존은 추세선과 달리 오른쪽으로 연장되지 않는다 - 한때
연장했다가 되돌렸다). time2는 마지막 캔들 이후 미래 날짜여도 되며, 그 경우 새 캔들이 붙을
때마다 time2까지 이어서 평가한다. 첫 캔들처럼 직전 종가가 없으면 이탈과 갭 규칙, B안의
반응은 건너뛴다. 유동성 스윕과 near_zone(candle_patterns.py)도 같은 범위를 쓴다.

사후적으로 그린 존은 형성 시점(created_at) 이전 캔들에도 신호가 나올 수 있다 - 그래서
신호에 존 id/생성일(ref_id/ref_created_at)을 남겨 백테스트가 걸러낼 수 있게 한다.

이 모듈은 존 신호만 만든다. 캔들패턴/EMA 등 다른 신호의 자리 판정에는 연결하지 않는다.
요청마다 다시 계산한다(dashboard.py가 1시간 캐시 밖에서 호출).
"""
import pandas as pd

import line_side
from signal_types import Signal

SOURCE = "zone"


def _zone_label(top: float, bottom: float) -> str:
    return f"존 {bottom:,.0f}~{top:,.0f}"


def sweep_direction(o, h, l, c, top, bottom):
    """몸통이 돌아온 한쪽 꼬리만 판정한다. 양쪽 스윕이면 방향을 추정하지 않는다."""
    down = l < bottom and c >= bottom and o >= bottom
    up = h > top and c <= top and o <= top
    if down != up:
        return "long" if down else "short"
    return None


def _classify_day(o, h, l, c, pc, top, bottom, first_touch_only):
    """하루 한 존의 판정 -> (suffix, direction) 또는 None. pc는 None일 수 있다(첫 캔들)."""
    # 1) 이탈 우선 (마감이 넘어간 첫날만)
    if pc is not None:
        if c > top and pc <= top:
            return "상방 이탈 (롱)", "long"
        if c < bottom and pc >= bottom:
            return "하방 이탈 (숏)", "short"

    # 2) 유동성 스윕 (반응보다 우선, first_touch_only 무관)
    sweep = sweep_direction(o, h, l, c, top, bottom)
    if sweep == "long":
        return "지지 스윕 (매수 후보)", "long"
    if sweep == "short":
        return "저항 스윕 (매도 후보)", "short"

    # 3) 반응
    if o >= top:
        side = "support"
    elif o <= bottom:
        side = "resistance"
    else:  # 갭으로 존 안에서 시작 - 직전 종가가 있던 쪽을 기준으로 삼는다
        if pc is None:
            return None
        if pc > top:
            side = "support"
        elif pc < bottom:
            side = "resistance"
        else:
            return None  # 직전 종가도 존 안 -> 신호 없음

    if side == "support":
        if first_touch_only and not (pc is not None and pc > top):
            return None
        if l <= top and c >= bottom:
            return "지지 반응 (매수 후보)", "long"
    else:
        if first_touch_only and not (pc is not None and pc < bottom):
            return None
        if h >= bottom and c <= top:
            return "저항 반응 (매도 후보)", "short"
    return None


def compute_zone_signals(df: pd.DataFrame, lines: list, first_touch_only: bool = True) -> dict:
    """
    df: open_time/open/high/low/close 컬럼을 가진 캔들 데이터프레임 (0-based 연속 인덱스)
    lines: lines_store.list_lines()의 결과 (line_type이 "zone"인 행만 사용)

    반환: {row_index: [Signal("존 28,000~29,000 지지 반응 (매수 후보)", "long", source="zone",
                              ref_id=..., ref_created_at=...), ...]}
    """
    df = df.reset_index(drop=True)
    n = len(df)
    signals = {i: [] for i in range(n)}

    zones = [ln for ln in lines if ln["line_type"] == "zone"]
    if not zones or n == 0:
        return signals

    dates = df["open_time"].dt.strftime("%Y-%m-%d").tolist()
    opens = df["open"].tolist()
    highs = df["high"].tolist()
    lows = df["low"].tolist()
    closes = df["close"].tolist()

    for zone in zones:
        if zone["time1"] is None or zone["time2"] is None or zone["price2"] is None:
            continue
        top, bottom = zone["price1"], zone["price2"]
        label = _zone_label(top, bottom)

        for i in range(n):
            if dates[i] < zone["time1"] or dates[i] > zone["time2"]:
                continue
            pc = closes[i - 1] if i > 0 else None
            result = _classify_day(opens[i], highs[i], lows[i], closes[i], pc, top, bottom, first_touch_only)
            if result is None:
                continue
            suffix, direction = result
            signals[i].append(Signal(
                f"{label} {suffix}", direction, source=SOURCE,
                ref_id=zone["id"], ref_created_at=zone["created_at"],
            ))

    return signals


# 존 안에서 마감한 날: 마지막으로 존 밖에서 마감한 쪽(들어온 쪽) -> 이벤트
INSIDE_EVENT_BY_SIDE = {"above": "holding", "below": "capped"}
EVENT_LABEL_KR = {**line_side.EVENT_LABEL_KR, "holding": "지지 중", "capped": "저항 중"}
EVENT_DIRECTION = {**line_side.EVENT_DIRECTION, "holding": "long", "capped": "short"}


def _side_of_zone(close: float, top: float, bottom: float) -> str:
    if close > top:
        return "above"
    if close < bottom:
        return "below"
    return "inside"   # 경계 포함


def classify_zone_sides(df: pd.DataFrame, top: float, bottom: float, time1: str, time2: str) -> list:
    """존 하나의 날짜별 이벤트 - 존에 들어오기 전 쪽과 오늘 마감한 쪽을 비교한다(line_side.py와 같은 생각).

    존에 닿았거나(저가 <= 상단, 고가 >= 하단) 전날 종가가 존 안이었던 날:
      - 존 안 마감(경계 포함) -> 위에서 들어왔으면 "holding"(지지 중), 아래에서 들어왔으면 "capped"(저항 중).
        들어온 쪽 = 그날 이전에 가장 최근에 존 밖에서 마감한 날의 쪽. time1보다 앞의 캔들도 본다. 밖에서 마감한
        적이 한 번도 없으면 None. 양봉/음봉은 보지 않는다.
      - 들어오기 전과 같은 쪽으로 마감 -> 위 "support" / 아래 "resistance"
      - 반대쪽으로 마감, 또는 들어오기 전 쪽을 모름 -> 위 "break_up" / 아래 "break_down"
    닿지 않고 반대쪽으로 건너뛴 날도 돌파/이탈이다. 닿지 않고 같은 쪽에 있으면 None.

    time1 <= 날짜 <= time2(양 끝 포함)만 판정한다. 존 밖 마감일의 비교에서 첫날의 쪽은 바로 전날 종가로만 정하고, 그 종가도 존 안이면
    모르는 것으로 본다(더 앞은 보지 않는다). 전날 캔들 자체가 없으면(데이터의 첫 캔들) 비교할 종가가 없으므로
    그날은 신호가 없다. 그날 마감까지의 값만 쓴다(미래 참조 없음).

    반환: 행별 이벤트 이름(EVENT_LABEL_KR의 키) 또는 None."""
    events = []
    prev_close = None
    entry_side = None     # 존 밖 마감일의 비교에 쓰는, 존에 들어오기 전 쪽: "above" | "below" | None(모름)
    last_outside = None   # 가장 최근에 존 밖에서 마감한 쪽(존을 그린 기간보다 앞도 포함)
    started = False
    dates = df["open_time"].dt.strftime("%Y-%m-%d")
    for date, close, low, high in zip(dates, df["close"], df["low"], df["high"], strict=True):
        event = None
        side = _side_of_zone(close, top, bottom)
        if time1 <= date <= time2:
            prev_side = None if prev_close is None else _side_of_zone(prev_close, top, bottom)
            if not started:
                entry_side = prev_side if prev_side != "inside" else None
                started = True

            touched = low <= top and high >= bottom
            if side == "inside":
                event = INSIDE_EVENT_BY_SIDE.get(last_outside)
            else:
                if prev_side is not None and (touched or prev_side == "inside" or side != prev_side):
                    if side == entry_side:
                        event = "support" if side == "above" else "resistance"
                    else:
                        event = "break_up" if side == "above" else "break_down"
                entry_side = side
        if side != "inside":
            last_outside = side
        events.append(event)
        prev_close = close
    return events


def is_complete_zone(line: dict) -> bool:
    """판정할 수 있는 존인지(존이고 시간/가격이 다 있음)."""
    return line["line_type"] == "zone" and line["time1"] is not None and line["time2"] is not None and line["price2"] is not None


def compute_zone_side_signals(df: pd.DataFrame, lines: list) -> dict:
    """일봉 패널용 존 신호 - classify_zone_sides 규칙. 존 하나에 하루 최대 1개.

    df: open_time/close/low/high 컬럼을 가진 캔들 데이터프레임 (0-based 연속 인덱스)
    lines: lines_store.list_lines()의 결과 (line_type이 "zone"인 행만 사용)
    반환: {row_index: [Signal("존 28,000~29,000 지지", "long", source="zone", ref_id=..., ref_created_at=...), ...]}"""
    df = df.reset_index(drop=True)
    signals = {i: [] for i in range(len(df))}
    for zone in lines:
        if not is_complete_zone(zone):
            continue
        top, bottom = zone["price1"], zone["price2"]
        for i, event in enumerate(classify_zone_sides(df, top, bottom, zone["time1"], zone["time2"])):
            if event is None:
                continue
            signals[i].append(Signal(
                f"{_zone_label(top, bottom)} {EVENT_LABEL_KR[event]}", EVENT_DIRECTION[event], source=SOURCE,
                ref_id=zone["id"], ref_created_at=zone["created_at"],
            ))
    return signals
