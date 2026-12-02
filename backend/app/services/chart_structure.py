"""BTCUSDT 마감 일봉의 첫 저점 방어 → 넥라인 돌파 → 후속 지지 재시험."""
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from app.services import breakout_retest, dashboard, rapid_drop_signals, rapid_drop_support_history, rise_response

# 실험 초기 기준. 간격은 UTC 일봉의 인덱스 차이이며 양 끝을 포함한다.
LOW_TOLERANCE = 0.01
MIN_REBOUND = 0.03
MIN_LOW_GAP_BARS = 5
MAX_LOW_GAP_BARS = 30
CONFIRM_WAIT_BARS = 12

STAGE_LIMITS = {
    'low_retry': CONFIRM_WAIT_BARS,
    'double_bottom_confirmed': breakout_retest.RETEST_WAIT_BARS,
    'neckline_retest': breakout_retest.CANDIDATE_DISPLAY_BARS,
}
LABELS = {
    'low_retry': '롱 관찰 · 첫 저점 방어',
    'double_bottom_confirmed': '더블바텀 구조 확인 · 넥라인 종가 돌파',
    'neckline_retest': '롱 후보 · 넥라인 재시험 지지',
    'low_broken': '구조 실패 · 첫 저점 종가 이탈',
    'false_breakout': '돌파 실패 · 넥라인 아래 마감',
    'invalidated': '롱 후보 무효 · 넥라인 종가 이탈',
}
EXPIRY_LABELS = {
    'low_retry': '저점 재시도 관찰 만료',
    'double_bottom_confirmed': '넥라인 재시험 대기 만료',
    'neckline_retest': '롱 후보 표시 만료',
}
DROP_PHASES = ('sharp_drop', 'post_drop')


@dataclass
class DoubleBottom:
    first: dict
    neckline: dict
    retry: dict
    after_drop: bool
    last: dict | None = None
    issued_index: int = 0
    breakout_on: str | None = None

    def next_stage(self, index, bar, previous_close, rise_events=()):
        if self.last is None:
            return 'low_broken' if bar.close < self.first['price'] else 'low_retry'
        stage = self.last['kind']
        if index - self.issued_index > STAGE_LIMITS[stage]:
            return 'expired'
        neck = self.neckline['price']
        if stage == 'low_retry':
            if bar.close < self.first['price']:
                return 'low_broken'
            if breakout_retest.crossed_above(previous_close, neck, bar.close, neck):
                return 'double_bottom_confirmed'
        elif bar.close < neck:
            return 'invalidated' if stage == 'neckline_retest' else 'false_breakout'
        elif stage == 'double_bottom_confirmed' and breakout_retest.held_retest(bar, neck, neck):
            return 'neckline_retest'
        return None

    def shared_decision(self, kind, rise_events, breakout_events):
        """같은 스윙 저점 이탈이나 같은 돌파·가격·재시험일의 원본 사건에 연결한다."""
        if kind == 'low_broken':
            return next((e['id'] for e in rise_events
                         if e['kind'] == 'support_break' and e.get('source') == 'swing_low'
                         and e['pivot_date'] == self.first['date'] and e['price'] == self.first['price']), None)
        if kind == 'neckline_retest':
            for event in breakout_events:
                if (event['type'] == 'long_candidate'
                        and event['bottom'] == event['top'] == self.neckline['price']
                        and any(step['date'] == self.breakout_on
                                and step['type'] in ('breakout_up', 'breakdown_failed')
                                and step['bottom'] == step['top'] == self.neckline['price']
                                for step in event['steps'])):
                    return event['id']
        elif kind in ('invalidated', 'expired') and self.last['linked_event_id']:
            return next((e['id'] for e in breakout_events if e['type'] == kind
                         and self.last['linked_event_id'] in e['linked_ids']), None)
        return None

    def issue(self, kind, index, bar, rise_events, breakout_events, history_available):
        day = bar.open_time.date()
        date = day.isoformat()
        if kind == 'double_bottom_confirmed':
            self.breakout_on = date
        structure_id = f"double-bottom:BTCUSDT:1d:{self.first['date']}:{self.retry['date']}"
        limit = STAGE_LIMITS.get(kind)
        floor = self.neckline['price'] if self.breakout_on else self.first['price']
        linked = self.shared_decision(kind, rise_events, breakout_events)
        was_candidate = self.last is not None and self.last['kind'] == 'neckline_retest'
        publication = 'linked' if linked else 'independent'
        if not history_available and (kind == 'neckline_retest' or was_candidate):
            publication = 'pending'
        event = dict(id=f'{structure_id}:{kind}:{date}', structure_id=structure_id, kind=kind,
                     label=EXPIRY_LABELS[self.last['kind']] if kind == 'expired' else LABELS[kind],
                     occurred_on=date, close=float(bar.close), reference_price=floor,
                     invalid_below=floor, valid_through=(day + timedelta(days=limit)).isoformat() if limit else None,
                     first_low=self.first, neckline=self.neckline, retry_low=self.retry,
                     after_drop=self.after_drop, breakout_on=self.breakout_on,
                     previous_id=self.last['id'] if self.last else None,
                     linked_event_id=linked, publication=publication,
                     status='ended' if limit is None else 'new')
        self.last, self.issued_index = event, index
        return event


def between_pivots(bars, start, index, eligible_from, min_gap, max_gap):
    """첫 스윙과 재시도 사이에서 이미 마감된 봉만 시간순으로 돌려준다."""
    if start < eligible_from or not min_gap <= index - start <= max_gap:
        return []
    return bars[start + 1:index]


def _observe(index, bars, first, start, eligible_from, rows):
    """첫 저점은 우측 봉 마감 뒤에만 사용하고 중간 고점에서는 양 끝 봉을 뺀다."""
    between = between_pivots(bars, start, index, eligible_from, MIN_LOW_GAP_BARS, MAX_LOW_GAP_BARS)
    if not between:
        return None
    bar = bars[index]
    price = first['price']
    lower, upper = price * (1 - LOW_TOLERANCE), price * (1 + LOW_TOLERANCE)
    if bar.low > upper or bar.high < lower or bars[index - 1].close <= upper:
        return None
    # 허용 폭보다 깊은 꼬리만 남긴 회복은 두 저점의 유사성을 충족하지 않는다.
    if bar.close >= price and bar.low < lower:
        return None
    if any(b.close < price or b.low < lower for b in between):
        return None
    peak = max(between, key=lambda b: b.high)
    if peak.high < price * (1 + MIN_REBOUND) or bar.close > peak.high:
        return None
    return DoubleBottom(first=dict(date=first['date'], price=price, confirmed_on=first['confirmed_on']),
                        neckline=dict(date=peak.open_time.date().isoformat(), price=float(peak.high)),
                        retry=dict(date=bar.open_time.date().isoformat(), price=float(bar.low)),
                        after_drop=any(r['context']['drop_phase'] in DROP_PHASES for r in rows[start:index]))


def normalized_volume(frame):
    """없는 거래량은 결측으로 보존해 가격 구조와 거래량 근거를 독립적으로 평가한다."""
    if 'volume' not in frame:
        frame = frame.assign(volume=float('nan'))
    volume = pd.to_numeric(frame.volume, errors='coerce')
    return volume.where(volume.between(0, float('inf'), inclusive='left'))


def iter_structure_inputs(frame, versions, *, market_fields=('price_phase', 'surge_context', 'surge_sources'),
                          include_slope=True, drop_observations=None):
    """같은 마감봉의 시장·도형·거래량·종가 기울기를 한 번 계산해 각 구조가 공유한다."""
    if frame.empty:
        return
    cfg = rapid_drop_signals.config()
    volume = normalized_volume(frame)
    frame = frame.assign(volume=volume)
    drops = drop_observations
    if drops is None:
        drop_frame = frame.assign(volume=volume.fillna(0)) if volume.hasnans else frame
        drops = rapid_drop_signals.daily_observations(drop_frame, (), cfg)
    ratio_window = cfg.volume_bars + 1
    known_volume = volume.rolling(ratio_window).count().eq(ratio_window).tolist()
    versions = tuple(versions)
    rise = rise_response.build_timeline(frame, versions)
    breakouts = breakout_retest.build_days(frame, versions, rise)
    bars = frame.itertuples(index=False)
    for index, (bar, market, drop, breakout) in enumerate(zip(bars, rise, drops, breakouts, strict=True)):
        facts = market['details']['market']
        context = dict(market=market['market'], ema_regime=facts['ema_regime'],
                       price_direction=facts['price_direction'], drop_phase=drop.regime_phase,
                       accelerating=drop.accelerating_down, candle_shape=facts['candle_shape'],
                       volume_ratio=drop.volume_ratio_recent if known_volume[index] else None,
                       volume_bars=cfg.volume_bars)
        context.update((key, facts[key]) for key in market_fields)
        if include_slope:
            context.update(slope_recent=drop.recent_speed, slope_previous=drop.previous_speed, slope_bars=cfg.slope_bars)
        yield index, bar, market, breakout, context


class StructureTracker:
    """같은 마감봉을 따라 더블 패턴을 원래 순서로 전진시키고 그날의 원본 ID를 제공한다."""

    def __init__(self, swing_key, observe):
        self.swing_key = swing_key
        self.observe = observe
        self.indices = {}
        self.rows = []
        self.pattern = None
        self.eligible_from = 0

    def advance(self, index, bars, market, breakout, context, history_available):
        day = market['date']
        self.indices[day] = index
        swings = market['details']['market'][self.swing_key]
        if self.pattern is None and swings:
            first = swings[-1]
            self.pattern = self.observe(index, bars, first, self.indices[first['date']], self.eligible_from, self.rows)
        signal = None
        events = []
        if self.pattern is not None:
            bar = bars[index]
            stage = self.pattern.next_stage(index, bar, bars[index - 1].close, market['events'])
            if stage:
                signal = self.pattern.issue(stage, index, bar, market['events'], breakout['events'], history_available)
                if signal['publication'] == 'independent':
                    events.append(signal)
                if signal['status'] == 'ended':
                    self.pattern = None
                    self.eligible_from = index + 1
            else:
                signal = dict(self.pattern.last, status='maintained')
        row = dict(date=day, signal=signal, events=events, context=context)
        self.rows.append(row)
        return row


def structure_days(frame, versions, history_available, *, swing_key, observe, market_fields=()):
    tracker = StructureTracker(swing_key, observe)
    bars = []
    for index, bar, market, breakout, context in iter_structure_inputs(
            frame, versions, market_fields=market_fields, include_slope=False):
        bars.append(bar)
        tracker.advance(index, bars, market, breakout, context, history_available)
    return tracker.rows


def build_timeline(frame, versions=(), *, history_available=True):
    return structure_days(frame, versions, history_available, swing_key='swing_lows', observe=_observe)


def structure_response(day, now, enabled, timeline, *, multiple=False):
    empty = {'signals': []} if multiple else {'signal': None}
    result = dict(enabled=enabled,
                  symbol='BTCUSDT', interval='1d', date=day.isoformat(),
                  data_source=rapid_drop_signals.DATA_SOURCE, **empty, events=[], context=None, warnings=[])
    if not result['enabled']:
        return result
    frame = rapid_drop_signals.closed_daily_through(day, now)
    # 자동 구조는 봉에서 얻는다. 기존 후보와 연결할 때도 기록된 도형 버전만 읽는다.
    try:
        versions = rapid_drop_support_history.load_drawing_versions(as_of=day)['versions']
    except (OSError, ValueError):
        versions = []
        result['warnings'].append('도형 이력 조회 실패 · 기존 후보 연결과 독립 후보 발행 보류')
    row = timeline(frame, versions, history_available=not result['warnings'])[-1]
    return {**result, **row}


def response_for_date(day: date, now=None):
    return structure_response(day, now, dashboard.feature_flags.ENABLE_CHART_STRUCTURE_SIGNALS, build_timeline)
