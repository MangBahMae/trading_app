"""
RSI2 눌림 - 일봉 패널용 롱 신호 (docs/signal-redesign-spec.md 2-1d).

뜻: 큰 흐름은 오르는 중(EMA200 위)인데 며칠 급하게 눌렸다.

신호: 종가가 EMA200보다 높고 RSI(RSI_PERIOD)가 RSI_BELOW보다 낮은 날. 한 번 뜨면 끝날 때까지 다시 띄우지 않는다.
끝: 신호 다음 날부터, 종가가 최근 EXIT_MEAN_DAYS일(오늘 포함) 단순평균보다 높게 마감한 첫날. 끝난 날에는 새로 시작하지 않는다.

끝난 날의 문구(end_texts)는 신호가 아니다. 롱/숏 개수, 버튼 괄호의 숫자, 위험 단계에 넣지 않는다.
위험 단계는 다른 EMA 신호와 같다(trend_risk.OTHER). 무효선은 없다.
켜고 끄기: feature_flags.ENABLE_RSI2_DIP. 그날 마감까지의 값만 쓴다(미래 참조 없음).
"""
import pandas as pd

import rsi
from signal_types import Signal

RSI_PERIOD = 2
RSI_BELOW = 10
EXIT_MEAN_DAYS = 5

SIGNAL_TEXT = "RSI2 눌림"


def find_dips(df: pd.DataFrame) -> tuple[list[int], dict[int, int]]:
    """df: close/EMA200 컬럼(오름차순). 반환: (신호 행 목록, {끝난 행: 신호 행})"""
    close, ema200 = df["close"].tolist(), df["EMA200"].tolist()
    rsi2 = rsi.compute_rsi_wilder(df["close"], RSI_PERIOD).tolist()
    starts, ends, start = [], {}, None
    for i in range(len(close)):
        if start is None:
            if close[i] > ema200[i] and rsi2[i] < RSI_BELOW:   # 아직 값이 없으면(NaN) 거짓이다
                starts.append(i)
                start = i
        elif close[i] > sum(close[i - EXIT_MEAN_DAYS + 1:i + 1]) / EXIT_MEAN_DAYS:
            ends[i] = start
            start = None
    return starts, ends


def compute_dip_signals(df: pd.DataFrame) -> dict:
    """반환: {row_index: [Signal(...)]}"""
    return {i: [Signal(SIGNAL_TEXT, "long")] for i in find_dips(df)[0]}


def end_texts(ends: dict[int, int], dates: list[str]) -> dict[int, str]:
    """{끝난 행: "RSI2 눌림 종료 · 10-07 신호"}. 날짜는 신호가 난 날이다."""
    return {end: f"{SIGNAL_TEXT} 종료 · {dates[start][5:]} 신호" for end, start in ends.items()}
