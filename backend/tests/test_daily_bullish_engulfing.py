"""일봉 상승 장악형의 독립된 두 몸통 규칙과 UTC 마감 경계를 확인한다."""
from itertools import product
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from app.services.daily_bullish_engulfing import detect


DAY = pd.Timestamp('2024-01-12', tz='UTC')
NOW = DAY + pd.Timedelta(days=1)


def bar(day, open_, close, *, low=None, high=None, volume=1.):
    return SimpleNamespace(open_time=day, open=open_, high=max(open_, close) if high is None else high,
                           low=min(open_, close) if low is None else low, close=close, volume=volume)


def pair():
    return bar(DAY - pd.Timedelta(days=1), 101., 100., low=80., high=150.), bar(DAY, 100., 102.)


def test_detected_shape_preserves_ohlc_both_body_edges_and_occurrence_day():
    previous, current = pair()
    row = detect(previous, current, now=NOW)
    assert (row['status'], row['occurred_on'], row['reason']) == ('detected', '2024-01-12', None)
    assert row['previous'] == dict(date='2024-01-11', open=101., high=150., low=80., close=100.,
                                   body_low=100., body_high=101., volume=1.)
    assert row['current'] == dict(date='2024-01-12', open=100., high=102., low=100., close=102.,
                                  body_low=100., body_high=102., volume=1.)


@pytest.mark.parametrize(('opening', 'close', 'matches'), [
    (99., 102., True), (100., 102., True), (99., 101., True), (100., 101., False),
    (99., 100.99, False), (100.01, 102., False), (100., 100., False), (102., 99., False),
    (100., 101.00000000000001, True), (100.00000000000001, 102., False),
])
def test_only_body_edges_decide_the_shape(opening, close, matches):
    previous, _ = pair()
    # 꼬리 전체가 직전 범위를 감싸도 몸통 조건은 별도로 성립해야 한다.
    current = bar(DAY, opening, close, low=70., high=160.)
    row = detect(previous, current, now=NOW)
    assert (row['status'] == 'detected') == matches
    assert row['occurred_on'] == ('2024-01-12' if matches else None)


def test_all_small_price_combinations_match_independent_body_definition():
    for po, pc, o, c in product((100., 100.01, 100.02), repeat=4):
        row = detect(bar(DAY - pd.Timedelta(days=1), po, pc), bar(DAY, o, c), now=NOW)
        contains = (o <= pc, c >= po)
        equal_edges = (o, c) == (pc, po)
        expected = pc < po and c > o and all(contains) and not equal_edges
        assert row['status'] == ('detected' if expected else 'not_detected'), (po, pc, o, c)


@pytest.mark.parametrize(('field', 'invalid'), [
    ('open', None), ('close', float('nan')), ('low', float('-inf')), ('high', float('inf')),
    ('close', 0.), ('low', -1.), ('high', 99.), ('low', 103.),
])
@pytest.mark.parametrize('which', ['previous', 'current'])
def test_invalid_ohlc_on_either_candle_is_unavailable(field, invalid, which):
    previous, current = pair()
    setattr(previous if which == 'previous' else current, field, invalid)
    row = detect(previous, current, now=NOW)
    assert (row['status'], row['reason']) == ('unavailable', 'invalid_ohlc')
    assert row['occurred_on'] is None
    json.dumps(row, allow_nan=False)


def test_first_bar_and_nonconsecutive_dates_are_not_paired():
    previous, current = pair()
    assert detect(None, current, now=NOW)['reason'] == 'first_bar'
    for delta in (-2, 0, 1):
        previous.open_time = DAY + pd.Timedelta(days=delta)
        row = detect(previous, current, now=NOW + pd.Timedelta(days=1))
        assert (row['status'], row['reason']) == ('unavailable', 'nonconsecutive_days')


def test_utc_close_and_incomplete_or_misaligned_timestamps():
    previous, current = pair()
    current.close_time = NOW - pd.Timedelta(milliseconds=1)
    assert detect(previous, current, now=current.close_time)['reason'] == 'unclosed_bar'
    assert detect(previous, current, now=NOW)['status'] == 'detected'
    current.open_time = DAY.tz_convert('Asia/Seoul')
    assert detect(previous, current, now=NOW)['status'] == 'detected'
    current.close_time = DAY + pd.Timedelta(hours=1)
    assert detect(previous, current, now=NOW)['reason'] == 'invalid_time'
    del current.close_time
    for invalid in (pd.NaT, DAY.tz_localize(None), DAY + pd.Timedelta(hours=1)):
        current.open_time = invalid
        assert detect(previous, current, now=NOW)['reason'] == 'invalid_time'


@pytest.mark.parametrize('volume', [float('nan'), float('inf'), None, -1.])
def test_missing_volume_does_not_block_valid_shape(volume):
    previous, current = pair()
    current.volume = volume
    del previous.volume
    row = detect(previous, current, now=NOW)
    assert row['status'] == 'detected'
    assert row['current']['volume'] is None and row['previous']['volume'] is None
    json.dumps(row, allow_nan=False)
