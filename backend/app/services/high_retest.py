"""
직전 고점 재방문 - 일봉 패널용 숏 신호 (docs/signal-redesign-spec.md 2-5e).

뜻: 앞서 찍은 고점 자리로 다시 올라왔지만, 종가로는 그 고점을 넘지 못하고 음봉으로 끝났다.

1. 직전 고점: 오늘을 포함한 최근 HIGH_LOOKBACK + 1봉에서 오늘 고가가 가장 높은 날. 가장 최근 것 하나만 본다.
   오늘이 새 직전 고점이어도 오늘 신호는 그 전의 직전 고점으로 먼저 판정하고, 내일부터 바꾼다.
2. 고점 구간: 직전 고점 캔들의 몸통 위(시가와 종가 중 높은 쪽) ~ 꼬리 끝(고가).
3. 신호 (모두 만족). 닿을 때마다 낸다:
   - 직전 고점에서 RETEST_MIN_BARS ~ RETEST_MAX_BARS봉 뒤
   - 되밀림: 직전 고점 다음 날부터 어제까지 저가가 고점보다 MIN_PULLBACK 이상 내려간 적이 있다
   - 오늘 고가가 고점 구간의 아래쪽 끝 이상 (장중에 고점을 넘은 날도 된다)
   - 오늘 종가가 직전 고점 이하
   - 오늘이 음봉 (도지·망치 모양은 보지 않는다)

급락 저점 재방문(crash_retest.py)을 그대로 뒤집은 것이 아니다: 상승 폭 조건이 없고, 되밀림 조건이 있고, 음봉만 본다.

문구: "직전 고점 재방문 · 고점 87,396". 위험 단계는 선·존과 같다(trend_risk.OTHER: 위험이면 세고 금지면 뺀다).
무효선(Signal.invalid_above, invalidation.py): 직전 고점과 오늘 고가 중 높은 쪽.
같은 날 다른 숏이 있어도 둘 다 둔다. 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 모두 검증 전 시작값이다.
"""
import pandas as pd

from signal_types import Signal

HIGH_LOOKBACK = 20      # 직전 고점인지 볼 때 오늘과 함께 보는 앞쪽 봉 수
MIN_PULLBACK = 0.05     # 직전 고점에서 되밀린 폭의 하한(5%)
RETEST_MIN_BARS = 4     # 직전 고점에서 신호까지의 간격 하한
RETEST_MAX_BARS = 75    # 상한

SIGNAL_TEXT = "직전 고점 재방문"


def find_high_retests(df: pd.DataFrame) -> dict[int, int]:
    """df: open/high/low/close 컬럼(오름차순). 반환: {신호 행: 직전 고점 행} - 신호가 있는 날만 담는다."""
    op, hi, lo, cl = (df[col].tolist() for col in ("open", "high", "low", "close"))
    retests, peak = {}, None
    for i in range(HIGH_LOOKBACK, len(cl)):
        if peak is not None and RETEST_MIN_BARS <= i - peak <= RETEST_MAX_BARS:
            zone_bottom = max(op[peak], cl[peak])
            pulled_back = min(lo[peak + 1:i]) <= hi[peak] * (1 - MIN_PULLBACK)
            if pulled_back and hi[i] >= zone_bottom and cl[i] <= hi[peak] and cl[i] < op[i]:
                retests[i] = peak
        if hi[i] >= max(hi[i - HIGH_LOOKBACK:i + 1]):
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
