"""BTCUSDT 마감 일봉의 고점 재시도, 넥라인 이탈과 후속 저항 재시험."""
from dataclasses import dataclass
from datetime import date, timedelta

from app.services import breakout_retest, chart_structure, dashboard, rise_response, rise_support

# 위쪽 꼬리와 작은 고점 갱신을 허용한다. 눌림은 고가 대비 종가로 확인한다.
HIGH_TOLERANCE = 0.01
MIN_PULLBACK_CLOSE = 0.02
MIN_HIGH_GAP_BARS = 5
MAX_HIGH_GAP_BARS = 30
CONFIRM_WAIT_BARS = 12
RETEST_WAIT_BARS = 8
CANDIDATE_DISPLAY_BARS = 8

WATCH = ('high_retry', 'high_retry_failed')
STAGE_LIMITS = {
    'high_retry': CONFIRM_WAIT_BARS, 'high_retry_failed': CONFIRM_WAIT_BARS,
    'double_top_confirmed': RETEST_WAIT_BARS, 'neckline_retest_short': CANDIDATE_DISPLAY_BARS,
}
LABELS = {
    'high_retry': '숏 관찰 · 첫 고점 재시도',
    'high_retry_failed': '숏 관찰 · 고점 재시도 실패',
    'double_top_confirmed': '더블탑 구조 확인 · 넥라인 종가 이탈',
    'neckline_retest_short': '숏 후보 · 넥라인 재시험 저항',
    'high_broken': '구조 실패 · 첫 고점 상향 돌파',
    'false_breakdown': '하향 이탈 실패 · 넥라인 종가 회복',
    'invalidated': '숏 후보 무효 · 넥라인 종가 회복',
}
EXPIRY_LABELS = {
    'high_retry': '고점 재시도 관찰 만료', 'high_retry_failed': '고점 재시도 관찰 만료',
    'double_top_confirmed': '넥라인 저항 재시험 대기 만료', 'neckline_retest_short': '숏 후보 표시 만료',
}


@dataclass
class DoubleTop:
    first: dict
    neckline: dict
    retry: dict
    after_surge: bool
    last: dict | None = None
    issued_index: int = 0
    peak_failure: dict | None = None
    breakdown_on: str | None = None
    retest_on: str | None = None

    @property
    def ceiling(self):
        return self.first['price'] * (1 + HIGH_TOLERANCE)

    def link_peak_failure(self, events):
        # PR #2는 같은 시도에서 더 높은 재시도 봉을 택하거나 넥라인 이탈 뒤에 실패를 확인할 수 있다.
        # 최초 구조의 두 고점은 고정하고 실제 발행일에만 근거를 보탠다.
        if self.peak_failure:
            return
        for e in events:
            if (e['kind'] == 'high_retry_failed'
                    and e['first_peak_day'] == self.first['date'] and e['first_peak'] == self.first['price']
                    and e['retry_day'] >= self.retry['date'] and self.retry['price'] <= e['retry_peak'] <= self.ceiling):
                self.peak_failure = {k: e[k] for k in ('id', 'date', 'retry_day', 'retry_peak', 'confirmation_below')}
                self.last = dict(self.last, peak_failure=self.peak_failure)
                return

    def next_stage(self, index, bar, previous_close, rise_events):
        if self.last is None:
            return 'high_retry'
        stage = self.last['kind']
        day = bar.open_time.date().isoformat()
        if index - self.issued_index > STAGE_LIMITS[stage] or day > self.last['valid_through']:
            return 'expired'
        neck = self.neckline['price']
        self.link_peak_failure(rise_events)
        if stage in WATCH:
            if bar.close > self.ceiling:
                return 'high_broken'
            if breakout_retest.crossed_below(previous_close, neck, bar.close, neck):
                return 'double_top_confirmed'
            if self.peak_failure and stage == 'high_retry':
                return 'high_retry_failed'
        elif bar.close >= neck:
            return 'invalidated' if stage == 'neckline_retest_short' else 'false_breakdown'
        elif stage == 'double_top_confirmed':
            if self.retest_on is None and rise_support.touched_from_below(bar, previous_close, neck, neck):
                self.retest_on = day
                # 오늘의 접촉을 표시하되 이미 반환한 과거 확인봉은 바꾸지 않는다.
                self.last = dict(self.last, retest_on=day)
            if self.retest_on and rise_support.rejected_below(bar, previous_close, neck):
                return 'neckline_retest_short'
        return None

    def shared_decision(self, kind, rise_events, breakout_events):
        neck = self.neckline['price']
        if kind == 'high_retry_failed':
            return self.peak_failure['id']
        if kind == 'high_broken' and self.peak_failure:
            return next((e['id'] for e in rise_events if e['kind'] == 'high_watch_released'
                         and e['related_id'] == self.peak_failure['id']), None)
        if kind == 'neckline_retest_short':
            for e in breakout_events:
                if (e['type'] == 'short_candidate' and e['breakout_date'] == self.breakdown_on
                        and e['retest_date'] == self.retest_on
                        and e['breakout_bottom'] == e['retest_bottom'] == e['bottom'] == neck):
                    return e['id']
            # 상승 대응은 수동 도형 외에 확정 스윙 저점에서도 같은 후보를 낼 수 있다.
            return next((e['id'] for e in rise_events if e['kind'] == 'support_retest_short'
                         and e['price'] == neck and e['break_date'] == self.breakdown_on
                         and e['touch_date'] == self.retest_on), None)
        if kind == 'false_breakdown':
            return next((e['id'] for e in breakout_events if e['type'] == 'breakdown_failed'
                         and e['breakout_date'] == self.breakdown_on
                         and e['breakout_bottom'] == e['top'] == neck), None)
        if kind in ('invalidated', 'expired') and self.last['kind'] == 'neckline_retest_short':
            candidate_id = self.last['linked_event_id']
            if candidate_id:
                for e in breakout_events:
                    if e['type'] == kind and candidate_id in e['linked_ids']:
                        return e['id']
                if kind == 'invalidated':
                    return next((e['id'] for e in rise_events if e['kind'] == 'support_reclaimed'
                                 and e['related'] == candidate_id), None)
        return None

    def issue(self, kind, index, bar, rise_events, breakout_events, history_available):
        day = bar.open_time.date()
        stamp = day.isoformat()
        structure_id = f"double-top:BTCUSDT:1d:{self.first['date']}:{self.retry['date']}"
        neck = self.neckline['price']
        long_exit = None
        if kind == 'double_top_confirmed':
            self.breakdown_on = stamp
            source = next((e for e in breakout_events if e['type'] == 'long_exit' and e['bottom'] == neck), None)
            if source is None:
                source = next((e for e in rise_events if e.get('price') == neck and rise_response.long_exit_label(e)), None)
            long_exit = dict(id=source['id'] if source else f'{structure_id}:long_exit_caution:{stamp}',
                             label='기존 롱 종료 주의 · 넥라인 이탈', occurred_on=stamp,
                             linked_event_id=source['id'] if source else None)
        linked = self.shared_decision(kind, rise_events, breakout_events)
        was_candidate = self.last and self.last['kind'] == 'neckline_retest_short'
        publication = 'linked' if linked else 'independent'
        if not linked and not history_available and (kind == 'neckline_retest_short' or was_candidate):
            publication = 'pending'
        limit = STAGE_LIMITS.get(kind)
        valid_through = (day + timedelta(days=limit)).isoformat() if limit else None
        if kind == 'high_retry_failed':
            valid_through = self.last['valid_through']  # 원본 실패 확인으로 관찰 시한을 연장하지 않는다.
        else:
            self.issued_index = index
        event = dict(id=f'{structure_id}:{kind}:{stamp}', structure_id=structure_id, kind=kind,
                     label=EXPIRY_LABELS[self.last['kind']] if kind == 'expired' else LABELS[kind],
                     occurred_on=stamp, close=float(bar.close), reference_price=neck if self.breakdown_on else self.first['price'],
                     invalidation=dict(price=neck if self.breakdown_on else self.ceiling,
                                       comparison='gte' if self.breakdown_on else 'gt'),
                     valid_through=valid_through, first_high=self.first, neckline=self.neckline, retry_high=self.retry,
                     after_surge=self.after_surge, peak_failure=self.peak_failure,
                     breakdown_on=self.breakdown_on, retest_on=self.retest_on, long_exit=long_exit,
                     previous_id=self.last['id'] if self.last else None, linked_event_id=linked,
                     publication=publication, status='new' if limit else 'ended')
        self.last = event
        return event


def _observe(index, bars, first, start, eligible_from, rows):
    between = chart_structure.between_pivots(bars, start, index, eligible_from, MIN_HIGH_GAP_BARS, MAX_HIGH_GAP_BARS)
    if not between:
        return None
    price = first['price']
    lower, upper = price * (1 - HIGH_TOLERANCE), price * (1 + HIGH_TOLERANCE)
    bar = bars[index]
    if not lower <= bar.high <= upper or bars[index - 1].close >= lower:
        return None
    if any(b.high > upper for b in between) or min(b.close for b in between) > price * (1 - MIN_PULLBACK_CLOSE):
        return None
    trough = min(between, key=lambda b: b.low)
    if bar.close < trough.low:  # 재시도와 이탈이 같은 봉이면 선후를 알 수 없다.
        return None
    return DoubleTop(first={k: first[k] for k in ('date', 'price', 'confirmed_on')},
                     neckline=dict(date=trough.open_time.date().isoformat(), price=float(trough.low)),
                     retry=dict(date=bar.open_time.date().isoformat(), price=float(bar.high)),
                     after_surge=any(r['context']['surge_context'] for r in rows[start:index]))


def build_timeline(frame, versions=(), *, history_available=True):
    return chart_structure.structure_days(frame, versions, history_available, swing_key='swing_highs', observe=_observe,
                                          market_fields=('price_phase', 'surge_context', 'surge_sources'))


def response_for_date(day: date, now=None):
    return chart_structure.structure_response(day, now, dashboard.feature_flags.ENABLE_DOUBLE_TOP_SIGNALS, build_timeline)
