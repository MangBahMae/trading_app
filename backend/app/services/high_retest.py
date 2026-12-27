"""
직전 고점 재방문 - 일봉 패널용 숏 신호 (docs/signal-redesign-spec.md 2-5e).

뜻: 앞서 찍은 고점 자리로 다시 올라왔지만, 종가로는 그 고점을 넘지 못했다.

1. 직전 고점: 하나만 기억한다. 오늘 신호는 어제까지 정해진 고점으로 먼저 판정하고, 아래처럼 바뀐 고점은 내일부터 쓴다.
   - 보통 직전 고점: 오늘을 포함한 최근 HIGH_LOOKBACK + 1봉에서 오늘 고가가 가장 높은 날
   - 급락하면 지운다: 급락 저점(crash_retest.py와 같은 기준과 상수)이 나온 날. 더 낮은 급락 저점이 또 나오면 다시 지운다
   - 급락 뒤 새 고점: 급락 저점 다음 날부터 나온 가장 높은 고가의 캔들. 더 높거나 같은 고가가 나오면 바뀐다.
     보통 직전 고점이 나오면 그것으로 돌아간다
2. 고점 구간: 직전 고점 캔들의 몸통 위(시가와 종가 중 높은 쪽) ~ 꼬리 끝(고가).
3. 신호 (모두 만족). 닿을 때마다 낸다:
   - 직전 고점에서 RETEST_MIN_BARS ~ RETEST_MAX_BARS봉 뒤
   - 되밀림: 직전 고점 다음 날부터 어제까지 저가가 고점보다 MIN_PULLBACK 이상 내려간 적이 있다
   - 오늘 고가가 고점 구간의 아래쪽 끝 이상 (장중에 고점을 넘은 날도 된다)
   - 오늘 종가가 직전 고점 이하
   - 보통 직전 고점이면 오늘이 음봉. 급락 뒤 새 고점이면 양봉이어도 된다 (도지·망치 모양은 보지 않는다)

급락 저점 재방문(crash_retest.py)을 그대로 뒤집은 것이 아니다: 상승 폭 조건이 없고, 되밀림 조건이 있고, 캔들 모양은 음봉인지만 본다.

문구: "직전 고점 재방문 · 고점 87,396". 위험 단계는 선·존과 같다(trend_risk.OTHER: 위험이면 세고 금지면 뺀다).
무효선(Signal.invalid_above, invalidation.py): 직전 고점과 오늘 고가 중 높은 쪽.
같은 날 다른 숏이 있어도 둘 다 둔다. 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 모두 검증 전 시작값이다.
"""
import pandas as pd

from crash_retest import CRASH_LOOKBACK, CRASH_MIN_DROP
from signal_types import Signal

HIGH_LOOKBACK = 20      # 직전 고점인지 볼 때 오늘과 함께 보는 앞쪽 봉 수
MIN_PULLBACK = 0.05     # 직전 고점에서 되밀린 폭의 하한(5%)
RETEST_MIN_BARS = 4     # 직전 고점에서 신호까지의 간격 하한
RETEST_MAX_BARS = 75    # 상한

SIGNAL_TEXT = "직전 고점 재방문"


def _is_crash_low(hi: list, lo: list, i: int) -> bool:
    """i행이 급락 저점인지 - crash_retest.find_crash_retests()와 같은 판정."""
    start = i - CRASH_LOOKBACK
    return lo[i] <= min(lo[start:i + 1]) and lo[i] / max(hi[start:i + 1]) - 1 <= -CRASH_MIN_DROP


def find_high_retests(df: pd.DataFrame) -> dict[int, int]:
    """df: open/high/low/close 컬럼(오름차순). 반환: {신호 행: 직전 고점 행} - 신호가 있는 날만 담는다."""
    op, hi, lo, cl = (df[col].tolist() for col in ("open", "high", "low", "close"))
    retests, peak, after_crash = {}, None, False      # after_crash: 급락 저점 뒤, 아직 보통 직전 고점이 안 나왔다
    for i in range(max(HIGH_LOOKBACK, CRASH_LOOKBACK), len(cl)):
        if peak is not None and RETEST_MIN_BARS <= i - peak <= RETEST_MAX_BARS:
            zone_bottom = max(op[peak], cl[peak])
            pulled_back = min(lo[peak + 1:i]) <= hi[peak] * (1 - MIN_PULLBACK)
            if pulled_back and hi[i] >= zone_bottom and cl[i] <= hi[peak] and (after_crash or cl[i] < op[i]):
                retests[i] = peak
        if hi[i] >= max(hi[i - HIGH_LOOKBACK:i + 1]):
            peak, after_crash = i, False
        elif _is_crash_low(hi, lo, i):
            peak, after_crash = None, True
        elif after_crash and (peak is None or hi[i] >= hi[peak]):
            peak = i
    return retests


def retest_signals(df: pd.DataFrame, retests: dict[int, int]) -> dict:
    """retests: find_high_retests()의 결과. 반환: {row_index: [Signal(...)]}"""
    high = df["high"].tolist()
    return {
        i: [Signal(f"{SIGNAL_TEXT} · 고점 {high[peak]:,.0f}", "short", invalid_above=max(high[peak], high[i]))]
        for i, peak in retests.items()
    }


def high_zone(df: pd.DataFrame, peak: int) -> dict:
    """차트의 고점 구간 띠: 직전 고점 캔들의 몸통 위(low) ~ 꼬리 끝(top)."""
    row = df.iloc[peak]
    return {"low": float(max(row["open"], row["close"])), "top": float(row["high"])}
