"""
바닥 도지/망치형/역망치형 - 일봉 패널용 참고 (docs/signal-redesign-spec.md 2-3b).

뜻: 급락한 뒤 바닥 근처에서 나온 방향 전환 모양의 캔들. 롱 개수에는 세지 않고 롱 버튼의 괄호로만 보여준다.

조건 (모두 만족):
- 급락 저점(crash_retest.is_crash_low)이 나온 지 MIN_BARS ~ MAX_BARS봉째. 오늘이 새 급락 저점이면 없다
- 급락 저점 다음 날부터 오늘까지의 캔들 몸통(시가·종가) 최고~최저로 만든 박스에서 오늘 종가가 아래쪽 FLOOR_MAX_POSITION 안
- 오늘이 도지/망치형/역망치형 (candle_patterns.compute_candle_shape의 모양 그대로). 앞에 며칠 내렸는지는 안 본다

문구: "바닥 도지", "바닥 망치형", "바닥 역망치형" (direction="reference"). 같은 날 candle_patterns의 도지·망치 신호가 이미 있으면
넣지 않는다(위험 단계로 막힌 것도 있는 것으로 본다). 무효선과 위험 단계 문구는 없다.
켜고 끄기: feature_flags.ENABLE_FLOOR_CANDLE. 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 검증 전 시작값이다.
"""
import pandas as pd

import candle_patterns
from crash_retest import CRASH_LOOKBACK, is_crash_low
from signal_types import Signal

MIN_BARS = 4                # 급락 저점에서 오늘까지의 간격 하한
MAX_BARS = 40               # 상한
FLOOR_MAX_POSITION = 0.25   # 박스 바닥(0)~꼭대기(1)에서 오늘 종가 위치의 상한

# 이 문구로 시작하는 참고는 롱 쪽이다 - 화면(DailySignalPanel.tsx의 UNCOUNTED_PREFIXES)이 이 앞머리로 방향을 안다
TEXT_PREFIX = "바닥 "


def _find(df: pd.DataFrame, shapes: list) -> dict[int, int]:
    op, hi, lo, cl = (df[col].tolist() for col in ("open", "high", "low", "close"))
    found, crash = {}, None
    for i in range(CRASH_LOOKBACK, len(cl)):
        if is_crash_low(hi, lo, i):
            crash = i
        if crash is None or not MIN_BARS <= i - crash <= MAX_BARS or shapes[i] is None:
            continue
        bodies = op[crash + 1:i + 1] + cl[crash + 1:i + 1]
        bottom, top = min(bodies), max(bodies)
        if top > bottom and (cl[i] - bottom) / (top - bottom) <= FLOOR_MAX_POSITION:
            found[i] = crash
    return found


def find_floor_candles(df: pd.DataFrame) -> dict[int, int]:
    """df: open/high/low/close/volume 컬럼(오름차순). 반환: {조건에 맞는 행: 급락 저점 행}"""
    return _find(df, candle_patterns.compute_candle_shape(df)["shape"].tolist())


def compute_floor_candle_signals(df: pd.DataFrame, candle_signals: dict) -> dict:
    """candle_signals: candle_patterns.compute_candle_streak_signals()의 결과(위험 단계 적용 전).
    반환: {row_index: [Signal(...)]} - candle_signals가 이미 있는 날은 뺀다."""
    shapes = candle_patterns.compute_candle_shape(df)["shape"].tolist()
    return {
        i: [Signal(f"{TEXT_PREFIX}{candle_patterns.PATTERN_LABEL_KR[shapes[i]]}", "reference")]
        for i in _find(df, shapes) if not candle_signals.get(i)
    }
