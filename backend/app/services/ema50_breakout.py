"""
EMA50 돌파는 며칠 버텨야 인정 - 일봉 패널용 (docs/signal-redesign-spec.md 2-1b).

sr_touch.compute_ema_side_signals()가 낸 EMA50 신호 중 아래 세 가지만 바꾼다. EMA50 저항, 그 밖의 지지와 하향 이탈,
EMA200은 그대로 둔다. 위험 단계의 저항 돌파/지지 붕괴(trend_risk.py)는 이 모듈을 쓰지 않아 영향이 없다.

- 넘은 첫날("EMA50 상향 돌파"가 뜨던 날): 개수에서 뺀다(direction="reference"). 문구는 넘기 전날의 간격으로 나눈다.
    간격 GAP_MAX_PCT 이하: "EMA50 위로 마감 · 3일 버티면 돌파"
    그보다 벌어짐        : "EMA50 위로 마감 · 이평선 5.0% 벌어짐"
- 돌파: 첫날을 포함해 HOLD_DAYS일 연속 EMA50 위에서 마감했고 간격이 GAP_MAX_PCT 이하였으면 HOLD_DAYS일째에 롱.
    "EMA50 돌파 · 3일 연속 위에서 마감". 같은 날의 "EMA50 지지"는 이것으로 바꾼다.
- 실패: HOLD_DAYS일을 채우기 전에 다시 아래로 마감하면 "EMA50 하향 이탈"의 문구만 "EMA50 돌파 실패"로 바꾼다(간격과 무관).

간격(%) = 넘기 전날의 EMA50 / EMA20 - 1. +면 EMA20이 EMA50보다 아래에 있다.
위/아래는 line_side.py와 같은 판정이다(종가가 EMA50과 같은 날은 전날 쪽 그대로).
켜고 끄기: feature_flags.ENABLE_EMA50_BREAKOUT_HOLD. 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 검증 전 시작값이다.
"""
from typing import NamedTuple

import pandas as pd

import line_side
from signal_types import Signal

EMA_COL = "EMA50"
HOLD_DAYS = 3        # 넘은 첫날을 포함해 EMA50 위에서 연속 마감해야 하는 일수
GAP_MAX_PCT = 3.0    # 넘기 전날 EMA20이 EMA50보다 이만큼(%)까지만 아래여야 돌파로 인정한다

FIRST_DAY, BREAKOUT, FAILED = "first_day", "breakout", "failed"
# 이 문구로 시작하는 참고는 롱에서 뺀 것이다 - 화면(DailySignalPanel.tsx의 UNCOUNTED_PREFIXES)이 이 앞머리로 방향을 안다
FIRST_DAY_PREFIX = f"{EMA_COL} 위로 마감"


class Event(NamedTuple):
    kind: str        # FIRST_DAY | BREAKOUT | FAILED
    gap: float       # 넘기 전날의 간격(%)


def find_breakouts(df: pd.DataFrame) -> dict[int, Event]:
    """df: close/low/high/EMA20/EMA50 컬럼(오름차순). 반환: {행: Event} - 이벤트가 있는 날만 담는다."""
    ema20, ema50 = df["EMA20"].tolist(), df[EMA_COL].tolist()
    events, start, gap = {}, None, None      # start: 위로 넘은 첫날(아래로 마감하면 None)
    for i, side_event in enumerate(line_side.classify_line_sides(df, ema50)):
        if pd.isna(ema50[i]):
            start = None
        elif side_event == "break_up":
            start, gap = i, (ema50[i - 1] / ema20[i - 1] - 1) * 100
            events[i] = Event(FIRST_DAY, gap)
        elif side_event == "break_down":
            if start is not None and i - start < HOLD_DAYS:
                events[i] = Event(FAILED, gap)
            start = None
        elif start is not None and i - start == HOLD_DAYS - 1 and gap <= GAP_MAX_PCT:
            events[i] = Event(BREAKOUT, gap)
    return events


def _signal(event: Event) -> Signal:
    if event.kind == BREAKOUT:
        return Signal(f"{EMA_COL} 돌파 · {HOLD_DAYS}일 연속 위에서 마감", "long")
    if event.kind == FAILED:
        return Signal(f"{EMA_COL} 돌파 실패", "short")
    detail = f"{HOLD_DAYS}일 버티면 돌파" if event.gap <= GAP_MAX_PCT else f"이평선 {event.gap:.1f}% 벌어짐"
    return Signal(f"{FIRST_DAY_PREFIX} · {detail}", "reference")


def apply_breakouts(df: pd.DataFrame, ema_signals: dict) -> dict:
    """ema_signals: sr_touch.compute_ema_side_signals()의 결과. 이벤트가 있는 날의 EMA50 신호를 바꾼 새 dict를 돌려준다.
    EMA50 신호는 하루 최대 1개이고 맨 앞에 있다. 안 닿고 위에서 마감한 돌파 날은 바꿀 신호가 없어 새로 넣는다."""
    out = dict(ema_signals)
    for i, event in find_breakouts(df).items():
        out[i] = [_signal(event)] + [s for s in ema_signals[i] if not s.text.startswith(f"{EMA_COL} ")]
    return out
