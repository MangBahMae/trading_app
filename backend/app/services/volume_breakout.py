"""
거래량 돌파 - 일봉 패널용 롱 신호 (docs/signal-redesign-spec.md 2-1e).

뜻: 거래량이 실리면서 최근 LOOKBACK_DAYS일 최고가를 종가로 넘었다.

신호 (모두 만족, 앞 LOOKBACK_DAYS일에 오늘은 안 들어간다):
- 종가가 EMA200보다 높다
- 종가가 앞 LOOKBACK_DAYS일의 최고가보다 높다
- 거래량이 앞 LOOKBACK_DAYS일 평균의 VOLUME_RATIO_MIN배보다 많다
오늘과 앞 LOOKBACK_DAYS일 중 거래량이 0인 날이 있으면 판정하지 않는다. 해당하는 날마다 띄운다(연달아 떠도 그대로).

문구: "거래량 돌파 · 평소의 3.5배". 위험 단계는 다른 EMA 신호와 같다(trend_risk.OTHER). 무효선은 없다.
켜고 끄기: feature_flags.ENABLE_VOLUME_BREAKOUT. 그날 마감까지의 값만 쓴다(미래 참조 없음).
"""
import pandas as pd

from signal_types import Signal

LOOKBACK_DAYS = 20
VOLUME_RATIO_MIN = 1.5

SIGNAL_TEXT = "거래량 돌파"


def find_breakouts(df: pd.DataFrame) -> dict[int, float]:
    """df: close/high/volume/EMA200 컬럼(오름차순). 반환: {신호 행: 거래량 배수}"""
    close, high, volume, ema200 = (df[col].tolist() for col in ("close", "high", "volume", "EMA200"))
    found = {}
    for i in range(LOOKBACK_DAYS, len(close)):
        before = slice(i - LOOKBACK_DAYS, i)
        if min(volume[before]) <= 0 or volume[i] <= 0:
            continue
        ratio = volume[i] / (sum(volume[before]) / LOOKBACK_DAYS)
        if close[i] > ema200[i] and close[i] > max(high[before]) and ratio > VOLUME_RATIO_MIN:   # EMA200이 아직 없으면(NaN) 거짓이다
            found[i] = ratio
    return found


def compute_breakout_signals(df: pd.DataFrame) -> dict:
    """반환: {row_index: [Signal(...)]}"""
    return {i: [Signal(f"{SIGNAL_TEXT} · 평소의 {ratio:.1f}배", "long")] for i, ratio in find_breakouts(df).items()}
