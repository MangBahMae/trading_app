"""
더블바텀 · 더블탑 - 일봉 패널/차트 표시 전용 (docs/signal-redesign-spec.md 2-7b). 신호가 아니라서 롱/숏 개수에 넣지 않는다.

더블바텀 기준(더블탑은 가격의 부호를 뒤집어 같은 규칙을 쓴다). 첫 저점 후보마다 하루씩 순서대로 보고, 그날 마감까지의 값만 쓴다(미래 참조 없음).
1. 첫 저점 A: 저가가 앞 LEFT_DAYS일보다 높지 않고, 뒤 RIGHT_DAYS일보다 낮은 날. A부터 MAX_DAYS일까지만 본다.
2. 가운데 고점 B(완성선): A 다음 날부터의 최고가. H = B - A.
3. B 다음 날 이후 종가가 B - H * PULLBACK_RATIO 이하로 마감하면(H는 A의 MIN_HEIGHT_RATIO 이상) 두 번째 저점을 잡는다.
   두 번째 저점은 B 다음 날부터의 최저가이고, 더 낮은 저가가 나오면 옮긴다.
4. 저가가 A보다 H * LOW_TOLERANCE 넘게 내려가면 그 A는 버린다.
5. 모양 조건: 두 번째 저점이 A보다 H * LOW_TOLERANCE 넘게 높지 않고, 두 저점 간격이 MIN_GAP_DAYS일 이상이고,
   A 앞 PRIOR_DAYS일 최고가가 A + H * PRIOR_DROP_RATIO 이상(떨어져서 온 저점)이어야 한다.
6. 완성: 종가 > B. 모양 조건을 못 갖췄으면 표시하지 않는다. 어느 쪽이든 그날을 새 B로 잡고 같은 A로 계속 본다.
7. 만드는 중: 모양 조건을 갖췄고, 두 번째 저점 뒤 FORMING_DAYS일 안이며, 그 뒤 종가가 H * BOUNCE_RATIO 이상 되오른 적이 있는 날.
8. 가운데 고점이 같은 완성은 하나만 남긴다: 먼저 완성된 것, 같은 날이면 두 저점 높이가 더 비슷한 것.

작은 패턴(small)은 차트에서 흐리게 그릴 것을 고르는 표시일 뿐이라, 나중에 더 큰 패턴이 완성되면 바뀔 수 있다.
숫자는 모두 검증 전 시작값이다. 꺼 둔 2층 엔진의 double_top.py, chart_structure.py와는 별개다.
"""
from dataclasses import dataclass

import pandas as pd

LEFT_DAYS = 5             # A는 앞 이만큼의 저가보다 높지 않다
RIGHT_DAYS = 2            # A는 뒤 이만큼의 저가보다 낮다
MAX_DAYS = 75             # A부터 이 일수까지만 본다
MIN_HEIGHT_RATIO = 0.05   # B가 A에서 이만큼은 떨어져 있어야 한다
PULLBACK_RATIO = 0.5      # B에서 높이의 이만큼 되밀려 마감하면 두 번째 저점을 잡는다
LOW_TOLERANCE = 0.45      # 두 저점의 높이 차이 한도 (높이에 대한 비율)
MIN_GAP_DAYS = 4          # 두 저점의 최소 간격
PRIOR_DAYS = 20           # A 앞에서 얼마나 떨어져 왔는지 보는 기간
PRIOR_DROP_RATIO = 0.5    # 그 기간 최고가가 A에서 높이의 이만큼은 위여야 한다
FORMING_DAYS = 10         # 두 번째 저점 뒤 이 일수까지만 "만드는 중"
BOUNCE_RATIO = 0.5        # 두 번째 저점에서 높이의 이만큼 되올라 마감해야 "만드는 중"
START_DAYS = 10           # 차트 선의 시작점을 찾는 기간 (A 앞)

BOTTOM, TOP = "long", "short"
COMPLETED, FORMING = "completed", "forming"
_LABELS = {BOTTOM: ("더블바텀", "저점"), TOP: ("더블탑", "고점")}


@dataclass(frozen=True)
class DoublePattern:
    """완성됐거나 만드는 중인 패턴 하나. first~day는 행 번호."""
    side: str
    first: int             # A
    middle: int            # B
    second: int            # 두 번째 저점/고점
    day: int               # 완성된 날 / 만드는 중인 그날
    first_price: float
    neckline: float        # B의 가격(완성선)
    second_price: float
    height: float


def _find(side: str, high: list, low: list, close: list) -> tuple[list[DoublePattern], dict[int, DoublePattern]]:
    """(완성된 것들, {만드는 중인 행: 그날 가장 높은 것})"""
    if side == TOP:   # 위아래를 뒤집으면 더블바텀과 같은 규칙
        high, low, close = [-v for v in low], [-v for v in high], [-v for v in close]
    count = len(close)
    completed: list[DoublePattern] = []
    forming: dict[int, list[DoublePattern]] = {}

    for first in range(LEFT_DAYS, count):
        a = low[first]
        after = low[first + 1:first + 1 + RIGHT_DAYS]
        if a > min(low[first - LEFT_DAYS:first]) or (after and a >= min(after)):
            continue
        prior_high = max(high[max(0, first - PRIOR_DAYS):first])
        middle = second = None
        b = height = 0.0
        for i in range(first + 1, min(count, first + MAX_DAYS + 1)):
            if second is None:
                if middle is None or high[i] > b:
                    middle, b = i, high[i]
                height = b - a
                if low[i] < a - LOW_TOLERANCE * height:
                    break
                if i > middle and height >= MIN_HEIGHT_RATIO * abs(a) and close[i] <= b - PULLBACK_RATIO * height:
                    second = min(range(middle + 1, i + 1), key=low.__getitem__)
            else:
                if low[i] < low[second]:
                    second = i
                if low[second] < a - LOW_TOLERANCE * height:
                    break
            if second is None:
                continue

            shaped = (low[second] <= a + LOW_TOLERANCE * height and second - first >= MIN_GAP_DAYS
                      and prior_high >= a + PRIOR_DROP_RATIO * height)
            if close[i] > b:
                if shaped:
                    completed.append(DoublePattern(side, first, middle, second, i, abs(a), abs(b), abs(low[second]), height))
                middle, b, second = i, high[i], None
            elif (shaped and second < i <= second + FORMING_DAYS
                  and max(close[second + 1:i + 1]) >= low[second] + BOUNCE_RATIO * height):
                forming.setdefault(i, []).append(
                    DoublePattern(side, first, middle, second, i, abs(a), abs(b), abs(low[second]), height))

    completed.sort(key=lambda p: (p.day, abs(p.second_price - p.first_price) / p.height))
    unique: dict[int, DoublePattern] = {}
    for p in completed:
        unique.setdefault(p.middle, p)
    return list(unique.values()), {i: max(found, key=lambda p: p.height) for i, found in forming.items()}


@dataclass(frozen=True)
class DoublePatterns:
    completed: list[DoublePattern]                 # 더블바텀 다음 더블탑, 각각 시간순
    forming: dict[str, dict[int, DoublePattern]]   # {side: {행: 패턴}}


def compute_double_patterns(df: pd.DataFrame) -> DoublePatterns:
    """df: high/low/close 컬럼(오름차순)."""
    prices = df["high"].tolist(), df["low"].tolist(), df["close"].tolist()
    found = {side: _find(side, *prices) for side in (BOTTOM, TOP)}
    return DoublePatterns([p for done, _ in found.values() for p in done], {side: f for side, (_, f) in found.items()})


def small_patterns(completed: list[DoublePattern]) -> set[DoublePattern]:
    """같은 방향의 더 큰 패턴과 저점(고점)을 같이 쓰거나 그 안에 들어 있는 작은 패턴."""
    main: list[DoublePattern] = []
    small = set()
    for p in sorted(completed, key=lambda p: -p.height):
        if any(p.side == q.side and ({p.first, p.second} & {q.first, q.second}
                                     or (q.first <= p.first and p.day <= q.second)) for q in main):
            small.add(p)
        else:
            main.append(p)
    return small


def pattern_texts(patterns: DoublePatterns) -> dict[int, dict[str, str]]:
    """{행: {side: 문구}}. 같은 날 같은 방향에는 하나만: 완성이 있으면 만드는 중보다 먼저, 완성이 여러 개면 높이가 가장 큰 것."""
    best: dict[tuple[int, str], tuple[tuple[bool, float], str]] = {}

    def offer(p: DoublePattern, done: bool, text: str) -> None:
        rank = (done, p.height)
        if (p.day, p.side) not in best or rank > best[p.day, p.side][0]:
            best[p.day, p.side] = (rank, text)

    for p in patterns.completed:
        offer(p, True, f"{_LABELS[p.side][0]} 완성 · 완성선 {p.neckline:,.0f}")
    for found in patterns.forming.values():
        for p in found.values():
            name, point = _LABELS[p.side]
            offer(p, False, f"{name} 만드는 중 · {point} {p.first_price:,.0f} · 완성선 {p.neckline:,.0f}")

    texts: dict[int, dict[str, str]] = {}
    for (day, side), (_, text) in best.items():
        texts.setdefault(day, {})[side] = text
    return texts


def _start_point(p: DoublePattern, high: list, low: list) -> tuple[int, float]:
    """선의 시작점: A 앞 START_DAYS일 중 고가가 가장 높은(더블탑은 저가가 가장 낮은) 날. 가격은 완성선을 넘지 않는다."""
    days = range(max(0, p.first - START_DAYS), p.first)
    if p.side == BOTTOM:
        day = max(days, key=high.__getitem__)
        return day, min(high[day], p.neckline)
    day = min(days, key=low.__getitem__)
    return day, max(low[day], p.neckline)


def chart_lines(patterns: DoublePatterns, df: pd.DataFrame, dates: list[str]) -> list[dict]:
    """차트에 그릴 W(M) 선: 완성된 것 전부와, 마지막 날에 만드는 중인 것. points는 시작점/첫 저점/가운데/두 번째 저점/끝."""
    high, low, close = df["high"].tolist(), df["low"].tolist(), df["close"].tolist()
    small = small_patterns(patterns.completed)

    def line(p: DoublePattern, status: str, end_price: float) -> dict:
        points = [_start_point(p, high, low), (p.first, p.first_price), (p.middle, p.neckline),
                  (p.second, p.second_price), (p.day, end_price)]
        return {"side": p.side, "status": status, "small": p in small, "height": p.height, "neckline": p.neckline,
                "points": [{"date": dates[day], "price": price} for day, price in points]}

    last = len(close) - 1
    return ([line(p, COMPLETED, p.neckline) for p in patterns.completed]
            + [line(found[last], FORMING, close[last]) for found in patterns.forming.values() if last in found])
