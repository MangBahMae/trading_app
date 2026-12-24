"""
골든크로스 · 데드크로스의 발생과 예고 - 일봉 패널/차트 표시 전용 (docs/signal-redesign-spec.md 2-6b).
신호가 아니라서 롱/숏 개수와 위험 단계에 넣지 않는다.

EMA는 앱의 계산(ma_regime.py의 EMA 컬럼)을 그대로 쓰고, 그날 마감까지의 값만 쓴다(미래 참조 없음).
조합(PAIRS)마다 하루에 최대 하나만 낸다.
1. 발생: 짧은 EMA가 긴 EMA를 위로 넘어 마감한 날 골든크로스, 아래로 내려 마감한 날 데드크로스. 그날 하루만.
   두 EMA가 정확히 같은 날은 직전에 있던 쪽에 그대로 있는 것으로 본다(line_side.py와 같은 방식).
2. 예고: 다음 날 종가가 얼마면 크로스가 나는지(필요 종가)를 오늘 마감 값으로 계산한다. k = 2 / (기간 + 1)
     필요 종가 = ((1 - k긴) * 긴EMA - (1 - k짧은) * 짧은EMA) / (k짧은 - k긴)
   짧은 EMA가 위에 있으면 데드크로스(필요 종가 아래로 마감하면 발생), 아래에 있으면 골든크로스(위로 마감하면 발생) 예고다.
   필요 종가까지 NOTICE_MAX_MOVE 이하로 남았거나 이미 지났으면 띄운다. 크로스가 난 날에는 그 조합의 예고를 띄우지 않는다.
"""
from dataclasses import dataclass

import pandas as pd

PAIRS = ((20, 50), (50, 200))   # (짧은 EMA 기간, 긴 EMA 기간)
NOTICE_MAX_MOVE = 0.05          # 오늘 종가에서 필요 종가까지의 변화율이 이만큼(5%) 이하로 남으면 예고한다

GOLDEN, DEAD = "golden", "dead"
CROSSED, NOTICE = "crossed", "notice"
_LABEL_KR = {GOLDEN: "골든크로스", DEAD: "데드크로스"}


@dataclass(frozen=True)
class EmaCross:
    """한 조합의 하루 표시. price/move는 예고(NOTICE)에만 있다."""
    fast: int                    # 짧은 EMA 기간
    slow: int                    # 긴 EMA 기간
    kind: str                    # GOLDEN | DEAD
    status: str                  # CROSSED | NOTICE
    price: float | None = None   # 필요 종가 - 다음 날 종가가 이 값을 넘으면 크로스가 난다
    move: float | None = None    # 필요 종가 / 오늘 종가 - 1


def required_close(fast_ema: float, slow_ema: float, fast: int, slow: int) -> float:
    """다음 날 종가가 이 값이면 두 EMA가 같아진다 - 넘어서면(골든은 위, 데드는 아래) 크로스가 난다."""
    k_fast, k_slow = 2 / (fast + 1), 2 / (slow + 1)
    return ((1 - k_slow) * slow_ema - (1 - k_fast) * fast_ema) / (k_fast - k_slow)


def compute_ema_crosses(df: pd.DataFrame) -> list[list[EmaCross]]:
    """df: close와 PAIRS에 나오는 EMA 컬럼(오름차순). 반환: 행별 발생/예고 목록(PAIRS 순서, 없으면 빈 목록)."""
    rows: list[list[EmaCross]] = [[] for _ in range(len(df))]
    for fast, slow in PAIRS:
        above = None   # 짧은 EMA가 긴 EMA 위에 있는지. None = 아직 모름
        for day, fast_ema, slow_ema, close in zip(rows, df[f"EMA{fast}"], df[f"EMA{slow}"], df["close"], strict=True):
            if pd.isna(fast_ema) or pd.isna(slow_ema):
                continue
            was_above = above
            if fast_ema != slow_ema:
                above = fast_ema > slow_ema
            if above is None:
                continue
            if was_above is not None and above != was_above:
                day.append(EmaCross(fast, slow, GOLDEN if above else DEAD, CROSSED))
                continue
            price = required_close(fast_ema, slow_ema, fast, slow)
            move = price / close - 1
            if above and move >= -NOTICE_MAX_MOVE:
                day.append(EmaCross(fast, slow, DEAD, NOTICE, price, move))
            elif not above and move <= NOTICE_MAX_MOVE:
                day.append(EmaCross(fast, slow, GOLDEN, NOTICE, price, move))
    return rows


def cross_text(cross: EmaCross) -> str:
    """패널 문구. 예) '데드크로스 예고 (50/200) · 내일 63,948 아래로 마감하면 발생 (-1.5%)', '데드크로스 발생 (50/200)'"""
    name, pair = _LABEL_KR[cross.kind], f"({cross.fast}/{cross.slow})"
    if cross.status == CROSSED:
        return f"{name} 발생 {pair}"
    if cross.kind == GOLDEN:
        side, passed = "위로", cross.move < 0
    else:
        side, passed = "아래로", cross.move > 0
    ending = "지금 가격이면 발생" if passed else f"{cross.move:+.1%}"
    return f"{name} 예고 {pair} · 내일 {cross.price:,.0f} {side} 마감하면 발생 ({ending})"


def cross_to_dict(cross: EmaCross) -> dict:
    return {"kind": cross.kind, "status": cross.status, "price": cross.price, "text": cross_text(cross)}
