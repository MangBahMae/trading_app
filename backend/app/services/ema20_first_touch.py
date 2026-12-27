"""
EMA20 첫 접촉 - 일봉 패널용 숏 신호 (docs/signal-redesign-spec.md 2-1c).

뜻: EMA20이 EMA50보다 한참 아래로 벌어진 하락에서, 한동안 EMA20 아래에 떨어져 있다가 처음으로 EMA20까지 되돌아왔다.

신호 (모두 만족):
- 어제 EMA20이 EMA50보다 GAP_MIN_PCT 이상 아래. 간격(%) = EMA50 / EMA20 - 1
- 어제까지 MIN_DAYS_AWAY일 이상 이어서 고가가 EMA20에 안 닿았다
- 오늘 고가가 EMA20 이상 (종가가 EMA20 위인지 아래인지는 안 본다)
- 첫 접촉이다: 한 번 닿으면 쓴 것이 되고, EMA20이 EMA50 이상으로 올라온 적이 있어야 다시 첫 접촉이 된다.
  벌어진 정도가 모자라 신호를 안 낸 접촉도 쓴 것으로 본다. 데이터 시작 직후는 첫 접촉인지 몰라 쓴 것으로 둔다.

문구: "EMA20 첫 접촉 · 이평선 6.2% 벌어짐". 위험 단계는 다른 EMA 신호와 같다(trend_risk.OTHER). 무효선은 없다.
켜고 끄기: feature_flags.ENABLE_EMA20_FIRST_TOUCH. 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 검증 전 시작값이다.
"""
import pandas as pd

from signal_types import Signal

GAP_MIN_PCT = 3.0     # 어제 EMA20이 EMA50보다 아래로 벌어진 폭의 하한(%)
MIN_DAYS_AWAY = 5     # 닿기 전에 EMA20에 안 닿고 지낸 연속 일수의 하한

SIGNAL_TEXT = "EMA20 첫 접촉"


def find_first_touches(df: pd.DataFrame) -> dict[int, float]:
    """df: high/EMA20/EMA50 컬럼(오름차순). 반환: {신호 행: 간격(%)} - 신호가 있는 날만 담는다."""
    high, ema20, ema50 = (df[col].tolist() for col in ("high", "EMA20", "EMA50"))
    touches, away, used = {}, 0, True      # away: EMA20에 안 닿은 연속 일수, used: 이번 하락의 첫 접촉이 이미 있었는지
    for i in range(1, len(high)):
        if pd.isna(ema50[i - 1]):
            continue
        if ema20[i] >= ema50[i]:
            used = False
        touched = high[i] >= ema20[i]
        if touched and away >= MIN_DAYS_AWAY and ema20[i - 1] < ema50[i - 1]:
            gap = (ema50[i - 1] / ema20[i - 1] - 1) * 100
            if not used and gap >= GAP_MIN_PCT:
                touches[i] = gap
            used = True
        away = 0 if touched else away + 1
    return touches


def compute_first_touch_signals(df: pd.DataFrame) -> dict:
    """반환: {row_index: [Signal(...)]}"""
    return {i: [Signal(f"{SIGNAL_TEXT} · 이평선 {gap:.1f}% 벌어짐", "short")] for i, gap in find_first_touches(df).items()}
