"""
장악형 상승 (bullish engulfing) - 일봉 패널용 롱 신호 (docs/signal-redesign-spec.md 2-4).

bearish_engulfing.py(장악형 하락)를 그대로 뒤집은 것이다. 숏에 쓰던 숫자를 옮겨서 롱에 맞는지는 검증 전이다.
daily_bullish_engulfing.py(꺼 둔 2층 엔진용)는 규칙이 다른 별개 모듈이다.

조건 (모두 만족):
1. 직전 캔들(t-1)이 음봉이고 몸통이 PREV_BODY_MIN_PCT 이상: (시가 - 종가) / 시가 * 100
2. 당일 캔들(t)이 양봉: 종가[t] > 시가[t]
3. 아래쪽 장악: 시가[t] <= 종가[t-1] * OPEN_TOLERANCE_RATIO
4. 위쪽 장악: 종가[t] >= 시가[t-1] * CLOSE_BREAK_RATIO

급락 직후 제외 (장악형 하락의 시세 분출 제외를 뒤집음): 직전 N봉 [t-N, t-1](N = PLUNGE_WINDOWS)의
(종가[t-1] - 시가[t-N]) / 시가[t-N] * 100 / N 이 -PLUNGE_PCT_PER_BAR_MIN 이하이면 카운트에서 뺀다(reference).

당일에만 내는 신호이고, 그날 마감까지의 값만 쓴다(미래 참조 없음).
"""
import pandas as pd

import volatility_expansion
from signal_types import Signal

PREV_BODY_MIN_PCT = 1.5
OPEN_TOLERANCE_RATIO = 1.001
CLOSE_BREAK_RATIO = 1.003
PLUNGE_WINDOWS = volatility_expansion.WINDOWS                    # 3, 4봉
PLUNGE_PCT_PER_BAR_MIN = volatility_expansion.CUM_PCT_PER_N_MIN  # 봉당 평균 4%

SIGNAL_TEXT = "장악형 상승 - 롱 신호"
PLUNGE_SUFFIX = " (급락 구간 - 카운트 제외)"


def _is_after_plunge(op: list, cl: list, i: int) -> bool:
    for window in PLUNGE_WINDOWS:
        if i < window:
            continue
        _, per_bar, _ = volatility_expansion.expansion_window(op[i - window], cl[i - 1], window)
        if per_bar <= -PLUNGE_PCT_PER_BAR_MIN:
            return True
    return False


def compute_bullish_engulfing_signals(df: pd.DataFrame) -> dict:
    """df: open/close 컬럼(오름차순). 반환: {row_index: [Signal(...)]} - 신호가 있는 날만 담는다."""
    op, cl = df["open"].tolist(), df["close"].tolist()
    signals = {}
    for i in range(1, len(op)):
        if (op[i - 1] - cl[i - 1]) / op[i - 1] * 100 < PREV_BODY_MIN_PCT:
            continue
        if cl[i] <= op[i]:
            continue
        if op[i] > cl[i - 1] * OPEN_TOLERANCE_RATIO or cl[i] < op[i - 1] * CLOSE_BREAK_RATIO:
            continue
        if _is_after_plunge(op, cl, i):
            signals[i] = [Signal(SIGNAL_TEXT + PLUNGE_SUFFIX, "reference")]
        else:
            signals[i] = [Signal(SIGNAL_TEXT, "long")]
    return signals
