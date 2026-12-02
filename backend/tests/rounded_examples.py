"""17개 종가의 완만한 굴곡과 이후의 넥라인 재시험. 고점 사례는 220−가격으로 반전한다."""
from test_chart_structure import bars


CLOSES = [110., 108.8, 107.7, 106.5, 105.2, 104.6, 104.15, 103.7, 103.3,
          103.15, 103.05, 103.15, 103.3, 104., 104.8, 105.6, 106.5]
TAIL = [(106.5, 114., 106., 113.), (113., 113.5, 110.9, 112.4),
        (112.4, 114.5, 112., 114.), (114., 114.3, 109.2, 110.)]


def candles(closes):
    prices = []
    for index, close in enumerate(closes):
        opening = closes[index-1] if index else close
        prices.append((opening, max(opening, close) + 1., min(opening, close) - .3, close))
    return prices


def frame_for(pattern, tail=None, *, closes=None):
    prices = candles(CLOSES if closes is None else closes) + (TAIL if tail is None else tail)
    if pattern == 'rounded_top':
        prices = [(220-o, 220-l, 220-h, 220-c) for o, h, l, c in prices]
    elif pattern != 'rounded_bottom':
        raise ValueError(pattern)
    return bars(prices)
