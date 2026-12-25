"""
투매 소진 - 일봉 패널용 롱 신호 (docs/signal-redesign-spec.md 2-5b).

뜻: 전날만큼 팔았는데 가격이 덜 밀렸다 = 누가 받아냈다.

조건 (모두 만족, 몸통 = |종가 - 시가| / 시가 * 100):
1. 전날이 장대음봉: 음봉이고 몸통 >= BIG_BEAR_MIN_PCT
2. 오늘 몸통 <= 전날 몸통 * BODY_MAX_RATIO (오늘이 양봉인지 음봉인지는 보지 않는다)
3. 오늘 거래량 >= 전날 거래량 * VOLUME_MIN_RATIO

문구: "투매 소진 · 거래량 평소의 5.3배". 평소 = 전날까지 이어진 장대음봉 묶음이 시작되기 전 AVG_VOLUME_DAYS일의 평균 거래량,
배수 = 오늘 거래량 / 평소. 그 기간이 안 채워지면(또는 평균이 0이면) 배수를 빼고 "투매 소진"만 쓴다. 배수는 표시용이고 조건이 아니다.

무효선(Signal.invalid_below, invalidation.py): 전날과 오늘 저가 중 낮은 쪽.

같은 날 매물소진 롱(exhaustion.py)이 있으면 패널에서는 투매 소진만 남긴다(prefer_climax). 매물소진 규칙 자체는 그대로다.
당일에만 내는 신호이고, 그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 모두 검증 전 시작값이다.
"""
import pandas as pd

from signal_types import Signal

BIG_BEAR_MIN_PCT = 3.5
BODY_MAX_RATIO = 0.7
VOLUME_MIN_RATIO = 0.8
AVG_VOLUME_DAYS = 20
FLOAT_TOLERANCE = 1e-9   # "정확히 70%/80%"가 소수 계산 오차로 빠지지 않게 하는 여유 (규칙 기준값 아님)

SIGNAL_TEXT = "투매 소진"
EXHAUSTION_LONG_TEXT = "매물소진 - 매수 신호"   # pipeline.daily_candle_signals가 내는 매물소진 롱 문구


def _volume_multiple(volume: list, big_bear: list, i: int) -> float | None:
    """오늘(i) 거래량이 평소의 몇 배인지. 전날(i-1)까지 이어진 장대음봉 묶음 직전 AVG_VOLUME_DAYS일과 비교한다."""
    start = i - 1
    while start > 0 and big_bear[start - 1]:
        start -= 1
    if start < AVG_VOLUME_DAYS:
        return None
    average = sum(volume[start - AVG_VOLUME_DAYS:start]) / AVG_VOLUME_DAYS
    return volume[i] / average if average > 0 else None


def compute_selling_climax_signals(df: pd.DataFrame) -> dict:
    """df: open/low/close/volume 컬럼(오름차순). 반환: {row_index: [Signal(...)]} - 신호가 있는 날만 담는다."""
    op, low, cl, volume = (df[col].tolist() for col in ("open", "low", "close", "volume"))
    body = [abs(c - o) / o * 100 for o, c in zip(op, cl, strict=True)]
    big_bear = [c < o and b >= BIG_BEAR_MIN_PCT for o, c, b in zip(op, cl, body, strict=True)]
    signals = {}
    for i in range(1, len(op)):
        if not big_bear[i - 1]:
            continue
        if body[i] > body[i - 1] * BODY_MAX_RATIO + FLOAT_TOLERANCE:
            continue
        if volume[i] < volume[i - 1] * VOLUME_MIN_RATIO - FLOAT_TOLERANCE:
            continue
        multiple = _volume_multiple(volume, big_bear, i)
        text = SIGNAL_TEXT if multiple is None else f"{SIGNAL_TEXT} · 거래량 평소의 {multiple:.1f}배"
        signals[i] = [Signal(text, "long", invalid_below=min(low[i - 1], low[i]))]
    return signals


def prefer_climax(signals: dict, climax_signals: dict) -> dict:
    """투매 소진이 있는 날의 매물소진 롱을 뺀 새 dict (입력은 바꾸지 않는다)."""
    return {
        i: [s for s in day if s.text != EXHAUSTION_LONG_TEXT] if i in climax_signals else day
        for i, day in signals.items()
    }
