"""
더블바텀 · 더블탑 - 일봉 패널/차트 표시 전용 (docs/signal-redesign-spec.md 2-7b). 신호가 아니라서 롱/숏 개수에 넣지 않는다.

더블바텀 기준(더블탑은 가격의 부호를 뒤집어 같은 규칙을 쓴다). 하루씩 순서대로 판정하고, 그날 마감까지의 값만 쓴다(미래 참조 없음).
1. A = 오늘 저가가 오늘 포함 LOOKBACK_DAYS일 최저가인 날. "만드는 중"이 되기 전에 새 최저가가 나오면 다시 잡는다.
2. B = A 다음 날부터의 최고가(완성선). H = B - A.
3. 만드는 중: B가 A보다 MIN_HEIGHT_RATIO 이상 높고, B 다음 날 이후 종가가 B - H * PULLBACK_RATIO 이하로 처음 마감한 날. 이때부터 A와 B는 고정.
4. 두 번째 저점 = B 다음 날부터 끝날 때까지의 최저가. 완성 판정의 간격(MIN_GAP_DAYS)에만 쓴다.
5. 만드는 중이 된 다음 날부터 차례로: 종가 < A - H * FAIL_RATIO 이면 실패 / 종가 > B 이면 끝(두 저점 간격이 MIN_GAP_DAYS 이상일 때만 완성)
   / A부터 MAX_DAYS일이면 끝. 만드는 중이 되기 전에도 MAX_DAYS일이면 버린다.
6. 끝난 날이 다시 최저가면 그날을 새 A로 잡는다.

숫자는 모두 검증 전 시작값이다. 꺼 둔 2층 엔진의 double_top.py, chart_structure.py와는 별개다.
"""
from dataclasses import dataclass

import pandas as pd

LOOKBACK_DAYS = 20        # 첫 저점/고점을 찾는 기간 (오늘 포함)
MIN_HEIGHT_RATIO = 0.05   # B가 A에서 이만큼은 떨어져 있어야 한다
PULLBACK_RATIO = 0.5      # B에서 높이의 이만큼 되밀리면 "만드는 중"
FAIL_RATIO = 0.5          # A를 높이의 이만큼 넘어서 마감하면 실패
MAX_DAYS = 40             # A부터 이 일수가 되면 끝
MIN_GAP_DAYS = 5          # 두 저점(고점) 간격이 이보다 짧으면 완성으로 치지 않는다
FILL_LEAD_DAYS = 20       # 차트 색칠: A 왼쪽으로 최대 이만큼 앞에서 시작

BOTTOM, TOP = "long", "short"
_LABELS = {BOTTOM: ("더블바텀", "저점"), TOP: ("더블탑", "고점")}

COMPLETED, TOO_CLOSE, FAILED, EXPIRED, ONGOING = "completed", "too_close", "failed", "expired", "ongoing"


@dataclass(frozen=True)
class DoublePattern:
    """만드는 중까지 간 패턴 하나. 값은 모두 행 번호(가격 제외)."""
    side: str
    first: int             # A
    neckline_at: int       # B
    second: int            # 두 번째 저점/고점
    forming: int           # 만드는 중이 된 날
    end: int               # 끝난 날 (아직 진행 중이면 마지막 행)
    result: str
    first_price: float
    neckline: float


def _find(side: str, high: list, low: list, close: list) -> list[DoublePattern]:
    if side == TOP:   # 위아래를 뒤집으면 더블바텀과 같은 규칙
        sign, high, low, close = -1, [-v for v in low], [-v for v in high], [-v for v in close]
    else:
        sign = 1
    found = []
    a = b = forming = second = None

    def add(end, result):
        found.append(DoublePattern(side, a, b, second, forming, end, result, sign * low[a], sign * high[b]))

    for i in range(len(close)):
        is_extreme = i >= LOOKBACK_DAYS - 1 and low[i] == min(low[i - LOOKBACK_DAYS + 1:i + 1])
        if forming is None:
            if is_extreme:
                a, b = i, None
                continue
            if a is None:
                continue
            if b is None or high[i] > high[b]:
                b = i
            if i - a >= MAX_DAYS:
                a = b = None
                continue
            height = high[b] - low[a]
            if i > b and height >= abs(low[a]) * MIN_HEIGHT_RATIO and close[i] <= high[b] - height * PULLBACK_RATIO:
                forming = i
                second = min(range(b + 1, i + 1), key=low.__getitem__)
            continue

        if low[i] < low[second]:
            second = i
        if close[i] < low[a] - (high[b] - low[a]) * FAIL_RATIO:
            result = FAILED
        elif close[i] > high[b]:
            result = COMPLETED if second - a >= MIN_GAP_DAYS else TOO_CLOSE
        elif i - a >= MAX_DAYS:
            result = EXPIRED
        else:
            continue
        add(i, result)
        a, b, forming, second = (i if is_extreme else None), None, None, None

    if forming is not None:
        add(len(close) - 1, ONGOING)
    return found


def compute_double_patterns(df: pd.DataFrame) -> list[DoublePattern]:
    """df: high/low/close 컬럼(오름차순). 더블바텀 다음 더블탑, 각각 시간순."""
    prices = df["high"].tolist(), df["low"].tolist(), df["close"].tolist()
    return _find(BOTTOM, *prices) + _find(TOP, *prices)


def pattern_texts(patterns: list[DoublePattern]) -> dict[int, dict[str, str]]:
    """{행: {side: 문구}} - 만드는 중인 날들과 완성된 날만. 완성이 아닌 채로 끝난 날에는 아무것도 없다."""
    texts: dict[int, dict[str, str]] = {}
    for p in patterns:
        name, point = _LABELS[p.side]
        forming_end = p.end + 1 if p.result == ONGOING else p.end
        for i in range(p.forming, forming_end):
            texts.setdefault(i, {})[p.side] = f"{name} 만드는 중 · {point} {p.first_price:,.0f} · 완성선 {p.neckline:,.0f}"
        if p.result == COMPLETED:
            texts.setdefault(p.end, {})[p.side] = f"{name} 완성 · 완성선 {p.neckline:,.0f}"
    return texts


def fill_start(pattern: DoublePattern, close: list) -> int:
    """색칠 시작 행: A에서 왼쪽으로 가며 종가가 계속 완성선 안쪽(더블바텀은 아래)인 첫날. 최대 FILL_LEAD_DAYS일 앞."""
    start = pattern.first
    first_allowed = max(0, pattern.first - FILL_LEAD_DAYS)
    while start > first_allowed:
        previous = close[start - 1]
        inside = previous < pattern.neckline if pattern.side == BOTTOM else previous > pattern.neckline
        if not inside:
            break
        start -= 1
    return start


def chart_fills(patterns: list[DoublePattern], close: list, dates: list[str]) -> list[dict]:
    """차트에 칠할 완성된 패턴만."""
    return [
        {"side": p.side, "start": dates[fill_start(p, close)], "end": dates[p.end], "neckline": p.neckline}
        for p in patterns if p.result == COMPLETED
    ]
