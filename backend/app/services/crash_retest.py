"""
급락 저점 재방문 - 일봉 패널용 롱 신호 (docs/signal-redesign-spec.md 2-5c).

뜻: 크게 떨어지며 찍은 저점 자리로 다시 내려왔지만, 종가로는 그 저점을 지켰다.

1. 급락 저점: 오늘을 포함한 최근 CRASH_LOOKBACK + 1봉에서 오늘 저가가 가장 낮고, 같은 기간 최고가보다 CRASH_MIN_DROP 이상 낮은 날.
   가장 최근 것 하나만 본다. 오늘이 새 급락 저점이어도 오늘 신호는 그 전의 급락 저점으로 먼저 판정하고, 내일부터 바꾼다.
2. 저점 구간: 급락 저점 캔들의 꼬리 끝(저가) ~ 몸통 아래(시가와 종가 중 낮은 쪽).
3. 신호 (모두 만족). 닿을 때마다 낸다:
   - 급락 저점에서 RETEST_MIN_BARS ~ RETEST_MAX_BARS봉 뒤
   - 오늘 저가가 저점 구간의 위쪽 끝 이하 (장중에 저점보다 더 내려간 날도 된다)
   - 오늘 종가가 급락 저점 이상
   - 오늘이 양봉이거나 도지/망치형/역망치형 (candle_patterns.compute_candle_shape의 모양 그대로)

문구: "급락 저점 재방문 · 저점 59,131". 위험 단계는 선·존과 같다(trend_risk.OTHER: 위험이면 세고 금지면 뺀다).
무효선(Signal.invalid_below, invalidation.py): 급락 저점과 오늘 저가 중 낮은 쪽.
같은 날 다른 롱이 있어도 둘 다 둔다. 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 모두 검증 전 시작값이다.
"""
import pandas as pd

import candle_patterns
from signal_types import Signal

CRASH_LOOKBACK = 20     # 급락 저점인지 볼 때 오늘과 함께 보는 앞쪽 봉 수
CRASH_MIN_DROP = 0.20   # 그 기간 최고가에서 저점까지의 하락률 하한(20%)
RETEST_MIN_BARS = 4     # 급락 저점에서 신호까지의 간격 하한
RETEST_MAX_BARS = 75    # 상한

SIGNAL_TEXT = "급락 저점 재방문"


def is_crash_low(hi: list, lo: list, i: int) -> bool:
    """i행(CRASH_LOOKBACK 이상)이 급락 저점인지. hi/lo: 고가/저가 목록."""
    start = i - CRASH_LOOKBACK
    return lo[i] <= min(lo[start:i + 1]) and lo[i] / max(hi[start:i + 1]) - 1 <= -CRASH_MIN_DROP


def find_crash_retests(df: pd.DataFrame) -> dict[int, int]:
    """df: open/high/low/close/volume 컬럼(오름차순). 반환: {신호 행: 급락 저점 행} - 신호가 있는 날만 담는다."""
    op, hi, lo, cl = (df[col].tolist() for col in ("open", "high", "low", "close"))
    shapes = candle_patterns.compute_candle_shape(df)["shape"].tolist()
    retests, crash = {}, None
    for i in range(CRASH_LOOKBACK, len(cl)):
        if crash is not None and RETEST_MIN_BARS <= i - crash <= RETEST_MAX_BARS:
            zone_top = min(op[crash], cl[crash])
            if lo[i] <= zone_top and cl[i] >= lo[crash] and (cl[i] > op[i] or shapes[i]):
                retests[i] = crash
        if is_crash_low(hi, lo, i):
            crash = i
    return retests


def retest_signals(df: pd.DataFrame, retests: dict[int, int]) -> dict:
    """retests: find_crash_retests()의 결과. 반환: {row_index: [Signal(...)]}"""
    low = df["low"].tolist()
    return {
        i: [Signal(f"{SIGNAL_TEXT} · 저점 {low[crash]:,.0f}", "long", invalid_below=min(low[crash], low[i]))]
        for i, crash in retests.items()
    }


def crash_zone(df: pd.DataFrame, crash: int) -> dict:
    """차트의 저점 구간 띠: 급락 저점 캔들의 꼬리 끝(low) ~ 몸통 아래(top)."""
    row = df.iloc[crash]
    return {"low": float(row["low"]), "top": float(min(row["open"], row["close"]))}
