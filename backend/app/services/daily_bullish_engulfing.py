"""연속된 두 UTC 마감 일봉의 몸통으로 일봉 상승 장악형 초안을 판정한다."""
from math import isfinite

import pandas as pd


_DAY = pd.Timedelta(days=1)
_MILLISECOND = pd.Timedelta(milliseconds=1)


def _utc(value):
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if pd.isna(stamp) or stamp.tzinfo is None:
        return None
    return stamp.tz_convert('UTC')


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _candle(bar, now):
    opening = _utc(getattr(bar, 'open_time', None))
    if opening is None or opening != opening.normalize():
        return None, 'invalid_time'
    next_day = opening + _DAY
    # 거래소 자료에는 UTC 23:59:59.999 마감 시각이 있다. 일자만 있는 고정 자료도 같은 경계를 쓴다.
    if hasattr(bar, 'close_time') and _utc(bar.close_time) != next_day - _MILLISECOND:
        return None, 'invalid_time'
    if next_day > now:
        return None, 'unclosed_bar'

    prices = {field: _number(getattr(bar, field, None)) for field in ('open', 'high', 'low', 'close')}
    if any(price is None or price <= 0 for price in prices.values()):
        return None, 'invalid_ohlc'
    lower = min(prices['open'], prices['close'])
    upper = max(prices['open'], prices['close'])
    if prices['low'] > lower or prices['high'] < upper:
        return None, 'invalid_ohlc'
    volume = _number(getattr(bar, 'volume', None))
    return dict(date=opening.date().isoformat(), **prices, body_low=lower, body_high=upper,
                volume=volume if volume is not None and volume >= 0 else None), None


def detect(previous, current, *, now=None):
    """마감 시점에 알 수 있었던 두 봉과 판정 상태를 돌려준다. 거래량은 부가 자료다."""
    now = pd.Timestamp.now(tz='UTC') if now is None else _utc(now)
    result = dict(status='unavailable', occurred_on=None, previous=None, current=None, reason=None)
    if now is None:
        return dict(result, reason='invalid_time')
    result['current'], issue = _candle(current, now)
    if issue or previous is None:
        return dict(result, reason=issue or 'first_bar')
    result['previous'], issue = _candle(previous, now)
    if issue:
        return dict(result, reason=issue)
    prev, today = result['previous'], result['current']
    if pd.Timestamp(current.open_time) - pd.Timestamp(previous.open_time) != _DAY:
        return dict(result, reason='nonconsecutive_days')
    detected = (prev['close'] < prev['open'] and today['close'] > today['open']
                and today['open'] <= prev['close'] and today['close'] >= prev['open']
                and (today['open'] < prev['close'] or today['close'] > prev['open']))
    return dict(result, status='detected' if detected else 'not_detected',
                occurred_on=today['date'] if detected else None)
