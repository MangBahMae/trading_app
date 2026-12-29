"""
사용자가 존을 긋는 방식을 옮긴 규칙 (docs/signal-redesign-spec.md 2-2b). 신호가 아니라 차트의 제안 존에만 쓴다.

1. 가격이 옆으로 움직인 구간(박스)을 찾는다.
2. 박스마다 천장 하나, 바닥 하나를 긋는다. 높이는 가장 바깥 꼬리 2~4개의 가운데 값이다.
3. 다른 박스라도 같은 가격이면 존 하나로 잇는다.
4. 길고 여러 번 닿은 존부터 남기고, 같은 시기에 바짝 붙은 존은 뺀다.

"변동폭의 배수"는 받은 캔들의 보통 하루 변동폭(_volatility)이 기준이다. 받은 캔들만 쓰므로 미래 참조가 없다.
숫자는 사용자가 직접 그은 차트 6장에 맞춘 값이라, 바꾸면 사용자와 다르게 긋게 된다.
"""
import numpy as np

# 박스 찾기
SPLIT_PENALTY = 120          # 구간을 하나 더 나눌 때의 벌점 (변동폭 제곱의 배수). 클수록 큰 박스만 남는다
MIN_BOX_BARS = 18            # 박스의 최소 길이
MIN_CLOSED_BARS = 30         # 이미 끝난 박스의 최소 길이
LIVE_BARS = 3                # 마지막 캔들에서 이만큼 안에 끝났으면 아직 진행 중인 박스로 본다
MIN_TURNS_LIVE = 2           # 천장 쪽과 바닥 쪽을 오간 횟수의 하한 (진행 중인 박스)
MIN_TURNS_CLOSED = 3         # (끝난 박스)
EDGE_SHARE = 0.25            # 박스 높이의 이만큼까지를 천장 쪽, 바닥 쪽으로 본다
SKIP_FIRST_BARS = 15         # 화면 왼쪽 끝에 걸린 박스는 어디서 시작했는지 몰라 뺀다

# 천장과 바닥의 높이 (변동폭의 배수)
LONG_WICK = 3.5              # 몸통에서 이보다 길게 나온 꼬리는 높이 계산에서 뺀다
TOUCH = 0.7                  # 이만큼 안에 온 꼬리는 존에 닿은 것으로 센다

# 잇기와 고르기 (변동폭의 배수)
SAME_PRICE = 2.0             # 가격 차이가 이 안이면 같은 존
COVERED = 0.55               # 가장 바깥 꼬리가 앞 존에서 이만큼 안이면 새로 긋지 않는다
MAX_GAP_BARS = 150           # 이보다 오래 떨어진 박스끼리는 잇지 않는다
LEFT_BY = 1.4                # 종가가 이만큼 벗어나면 존을 떠난 것
BACK_WITHIN = 0.45           # 떠난 뒤 이만큼 안으로 돌아오면 다시 닿은 것
MIN_SPACING = 1.8            # 같은 시기의 존끼리 이보다 가까우면 약한 쪽을 뺀다

# 모양
START_PAD_BARS = 10          # 박스보다 이만큼 앞에서 시작한다
THICKNESS_OF_RANGE = 0.027   # 두께 = 화면 가격 범위의 2.7%
MAX_THICKNESS = 2.0          # 단, 변동폭의 2배까지


def find_zones(open_, high, low, close) -> list[dict]:
    """캔들 한 화면(오름차순)에 존을 긋는다. 반환: [{top, bottom, start}], start는 행 번호. 센 존이 앞에 온다."""
    op, hi, lo, cl = (np.asarray(column, float) for column in (open_, high, low, close))
    vol = _volatility(cl)
    edges = [edge for first, last in _boxes(hi, lo, vol) for edge in _box_edges(op, hi, lo, cl, first, last, vol)]
    kept = []
    for zone in sorted(_merge(edges, vol), key=lambda z: -z["weight"]):
        zone["end"] = _first_return(zone, hi, lo, cl, vol)
        crowded = any(
            _gap(zone["price"], other["price"]) <= MIN_SPACING * vol
            and zone["start"] <= other["end"] and other["start"] <= zone["end"]
            for other in kept
        )
        if not crowded:
            kept.append(zone)
    price_range = float(hi.max() - lo.min())
    return [_shape(zone, price_range, vol) for zone in kept]


def _volatility(cl) -> float:
    """보통 하루 변동폭: 하루 등락(로그) 크기의 가운데 값 x 1.48"""
    return float(np.median(np.abs(np.diff(np.log(cl)))) * 1.48)


def _gap(a, b) -> float:
    return abs(np.log(a / b))


def _boxes(hi, lo, vol) -> list[tuple[int, int]]:
    """로그 가격을 평평한 구간으로 나눈다. 구간 안의 흩어짐과 구간 수의 벌점을 더한 값이 가장 작은 나누기. [(첫 행, 끝 행)]"""
    x = np.log((hi * lo) ** 0.5)
    n = len(x)
    sums, squares = np.r_[0, np.cumsum(x)], np.r_[0, np.cumsum(x * x)]
    cost, cut = np.zeros(n + 1), np.zeros(n + 1, int)
    for end in range(1, n + 1):
        start = np.arange(end)
        spread = (squares[end] - squares[start]) - (sums[end] - sums[start]) ** 2 / (end - start)
        total = cost[start] + spread + SPLIT_PENALTY * vol ** 2
        cut[end] = np.argmin(total)
        cost[end] = total[cut[end]]
    boxes, end = [], n
    while end > 0:
        boxes.append((int(cut[end]), int(end) - 1))
        end = cut[end]
    return [(first, last) for first, last in reversed(boxes) if last - first + 1 >= MIN_BOX_BARS]


def _box_edges(op, hi, lo, cl, first, last, vol) -> list[dict]:
    """박스 하나의 천장과 바닥. 못 쓰는 박스면 빈 목록."""
    bars, live = last - first + 1, last >= len(cl) - 1 - LIVE_BARS
    if first <= SKIP_FIRST_BARS or (bars < MIN_CLOSED_BARS and not live):
        return []
    tops = _outer_wicks(hi, np.maximum(op, cl), first, last, vol)
    bottoms = [-w for w in _outer_wicks(-lo, -np.minimum(op, cl), first, last, vol)]   # 뒤집으면 저점도 고점과 같은 식
    if not tops or not bottoms:
        return []
    used = 2 if bars < 30 else 3 if bars < 50 else 4
    ceiling, floor = float(np.median(tops[:used])), float(np.median(bottoms[:used]))
    if _turns(hi, lo, first, last, ceiling, floor) < (MIN_TURNS_LIVE if live else MIN_TURNS_CLOSED):
        return []
    return [_edge(ceiling, tops, first, last, vol), _edge(floor, bottoms, first, last, vol)]


def _edge(price, wicks, first, last, vol) -> dict:
    touches = sum(_gap(wick, price) <= TOUCH * vol for wick in wicks)
    weight = (last - first + 1) ** 0.5 * (1 + 0.25 * touches)
    return {"price": price, "tip": wicks[0], "start": first, "end": last, "weight": weight}


def _outer_wicks(wick, body, first, last, vol) -> list[float]:
    """박스 안 고점들의 가격, 바깥쪽부터. 몸통에서 너무 길게 나온 꼬리는 뺀다(전부 길면 그대로 둔다)."""
    n = len(wick)
    rows = [i for i in range(max(first, 2), min(last, n - 3) + 1)
            if wick[i] >= wick[i - 2:i].max() and wick[i] > wick[i + 1:i + 3].max()]
    if last == n - 1:   # 마지막 두 캔들은 뒤 캔들이 모자라 있는 만큼만 비교한다
        rows += [i for i in (n - 2, n - 1) if wick[i] == wick[max(first, i - 2):].max()]
    rows = [i for i in rows if abs(wick[i] / body[i] - 1) < LONG_WICK * vol] or rows
    return sorted((float(wick[i]) for i in rows), reverse=True)


def _turns(hi, lo, first, last, ceiling, floor) -> int:
    """천장 쪽과 바닥 쪽을 번갈아 오간 횟수"""
    margin = EDGE_SHARE * (ceiling - floor)
    sides = ["top" if hi[i] >= ceiling - margin else "bottom"
             for i in range(first, last + 1) if hi[i] >= ceiling - margin or lo[i] <= floor + margin]
    return sum(a != b for a, b in zip(sides, sides[1:]))


def _merge(edges, vol) -> list[dict]:
    """박스 순서대로 보면서 같은 가격의 앞 존에 잇는다. 가격은 무게로 평균 낸다."""
    zones = []
    for edge in edges:
        for zone in zones:
            same = _gap(edge["price"], zone["price"]) <= SAME_PRICE * vol
            covered = _gap(edge["tip"], zone["price"]) <= COVERED * vol
            if (same or covered) and edge["start"] - zone["end"] <= MAX_GAP_BARS:
                weight = zone["weight"] + edge["weight"]
                if same:
                    zone["price"] = (zone["price"] * zone["weight"] + edge["price"] * edge["weight"]) / weight
                zone["weight"] = weight
                zone["end"] = max(zone["end"], edge["end"])
                break
        else:
            zones.append(dict(edge))
    return zones


def _first_return(zone, hi, lo, cl, vol) -> int:
    """박스가 끝난 뒤 가격이 멀어졌다가 처음 되돌아와 닿은 행. 없으면 박스의 끝."""
    price, above = zone["price"], None
    for i in range(zone["end"], min(len(cl) - 1, zone["end"] + MAX_GAP_BARS) + 1):
        if above is None:
            if _gap(cl[i], price) > LEFT_BY * vol:
                above = cl[i] > price
        elif (lo[i] <= price * (1 + BACK_WITHIN * vol)) if above else (hi[i] >= price * (1 - BACK_WITHIN * vol)):
            return i
    return zone["end"]


def _shape(zone, price_range, vol) -> dict:
    price = float(zone["price"])
    half = min(THICKNESS_OF_RANGE * price_range, MAX_THICKNESS * vol * price) / 2
    return {"top": price + half, "bottom": price - half, "start": zone["start"] - START_PAD_BARS}
