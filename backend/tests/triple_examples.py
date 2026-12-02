"""세 번의 시험과 두 반등이 날짜별로 분리된 합성 BTCUSDT 마감 일봉."""
from test_chart_structure import SETUP, bars


# 3일 첫 저점 100, 6일 반등 110, 8일 두 번째 시험 100.5.
# 11일 반등 113, 13일 세 번째 시험 100.3. 넥라인은 113이다.
BOTTOM_SETUP = SETUP + [
    (102, 105, 101.5, 104), (104, 108, 103, 106), (106, 113, 104, 108),
    (108, 109, 104, 105), (105, 106, 100.3, 102),
]
WICK = (102, 114, 101.5, 112.5)
BREAK = (112.5, 115, 111.5, 114)
AWAY = (114, 116, 114, 115)
TOUCH = (115, 115.5, 112.5, 114)
REJECT = (114, 117, 114, 116)
RECLAIM = (115, 115.2, 111.5, 112.5)
LIFECYCLE = BOTTOM_SETUP + [WICK, BREAK, AWAY, TOUCH, REJECT, AWAY, RECLAIM]


def frame_for(pattern, prices=LIFECYCLE):
    if pattern == 'triple_bottom':
        return bars(prices)
    if pattern == 'triple_top':
        # 같은 경로를 뒤집으면 고점 110과 넥라인 97이다. 숏에는 추가 재하락이 필요하다.
        return bars([(210 - op, 210 - low, 210 - high, 210 - close) for op, high, low, close in prices])
    raise ValueError(pattern)


def horizontal(price):
    return dict(support_id='manual:7', key='manual:7:v1', kind='horizontal', bottom=price, top=price,
                known_from='2022-01-01', through='2022-06-01')
