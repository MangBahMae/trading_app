"""세 번의 독립된 가격대 시험을 관찰하고, 기존 더블 구조의 확인·재시험·종료 규칙을 적용한다."""
from collections import deque
from dataclasses import dataclass

from app.services import chart_structure, dashboard, double_top

# 형성 기준은 방향별로 조정할 수 있다. 세 번째 시험 이후의 기한은 기존 상태기를 쓴다.
LOW_TOLERANCE = 0.01
MIN_REBOUND = 0.03
MIN_LOW_GAP_BARS = 5
MAX_LOW_GAP_BARS = 30
HIGH_TOLERANCE = 0.01
MIN_PULLBACK_CLOSE = 0.02
MIN_HIGH_GAP_BARS = 5
MAX_HIGH_GAP_BARS = 30

STAGES = {
    'low_retry': 'watch', 'high_retry': 'watch',
    'double_bottom_confirmed': 'confirmed', 'double_top_confirmed': 'confirmed',
    'neckline_retest': 'candidate', 'neckline_retest_short': 'candidate',
    'low_broken': 'broken', 'high_broken': 'broken',
    'false_breakout': 'false_break', 'false_breakdown': 'false_break',
    'invalidated': 'invalidated', 'expired': 'expired',
}
BOTTOM_LABELS = {'watch': '롱 관찰 · 트리플바텀 가능성', 'confirmed': '트리플바텀 구조 확인 · 넥라인 종가 돌파',
                 'candidate': '롱 후보 · 트리플바텀 넥라인 재시험'}
TOP_LABELS = {'watch': '숏 관찰 · 트리플탑 가능성', 'confirmed': '트리플탑 구조 확인 · 넥라인 종가 이탈',
              'candidate': '숏 후보 · 트리플탑 넥라인 재시험'}


def _point(bar, price):
    return dict(date=bar.open_time.date().isoformat(), price=float(price))


class _TopLifecycle(double_top.DoubleTop):
    @property
    def ceiling(self):
        return self.first['price'] * (1 + HIGH_TOLERANCE)


@dataclass
class Formation:
    first: dict
    start: int
    second: dict | None = None
    first_turn: dict | None = None

    def next_turn(self, top, index, bars, gap):
        """양 끝을 뺀 각 구간에서 가격대를 온전히 벗어난 봉과 충분한 반등/눌림을 확인한다."""
        between = chart_structure.between_pivots(bars, self.start, index, 0, *gap)
        if not between:
            return None
        bar = bars[index]
        price = self.first['price']
        # 같은 가격대의 폭은 첫 시험에 고정하고, 각 반등·눌림의 크기는 해당 출발점에서 잰다.
        leg_price = self.second['price'] if self.second is not None else price
        if top:
            lower = price * (1 - HIGH_TOLERANCE)
            if bar.high < lower or between[-1].close >= lower or (self.second and bar.close > price):
                return None
            if min(b.close for b in between) > leg_price * (1 - MIN_PULLBACK_CLOSE) or not any(b.high < lower for b in between):
                return None
            trough = min(between, key=lambda b: b.low)
            neckline = min(trough.low, self.first_turn['price']) if self.first_turn else trough.low
            return _point(trough, trough.low) if bar.close >= neckline else None
        upper = price * (1 + LOW_TOLERANCE)
        if bar.low > upper or between[-1].close <= upper or not any(b.low > upper for b in between):
            return None
        peak = max(between, key=lambda b: b.high)
        neckline = max(peak.high, self.first_turn['price']) if self.first_turn else peak.high
        return _point(peak, peak.high) if peak.high >= leg_price * (1 + MIN_REBOUND) and bar.close <= neckline else None

    def lost(self, top, bar):
        price = self.first['price']
        if top:
            return bar.high > price * (1 + HIGH_TOLERANCE)
        return bar.close < price or bar.low < price * (1 - LOW_TOLERANCE)


def _anchors(signal, top):
    first, retry = ('first_high', 'retry_high') if top else ('first_low', 'retry_low')
    return signal[first]['date'], signal[retry]['date']


class TriplePattern:
    def __init__(self, top, seed, third, second_turn, prior_rows, history):
        self.top = top
        self.pattern = 'triple_top' if top else 'triple_bottom'
        self.tests = [seed.first, seed.second, third]
        self.turns = [seed.first_turn, second_turn]
        self.dates = {point['date'] for point in self.tests}
        self.id = ':'.join([self.pattern.replace('_', '-'), 'BTCUSDT', '1d', *(p['date'] for p in self.tests)])
        neckline = (min if top else max)(self.turns, key=lambda p: p['price'])
        self.after_surge = any(r['context']['surge_context'] for r in prior_rows)
        self.after_drop = any(r['context']['drop_phase'] in chart_structure.DROP_PHASES for r in prior_rows)
        if top:
            self.lifecycle = _TopLifecycle(seed.first, neckline, third, self.after_surge)
        else:
            self.lifecycle = chart_structure.DoubleBottom(seed.first, neckline, third, self.after_drop)
        self.related = {}
        for original in history:
            self.remember(original)
        self.last = self.last_double_id = self.retest_on = None

    def remember(self, original):
        """이 구조가 실제로 포함하는 두 시험의 기존 발생 ID를 발생 순서대로 보존한다."""
        if original and self.dates.issuperset(_anchors(original, self.top)):
            self.related[original['id']] = None
            if original['linked_event_id']:
                self.related[original['linked_event_id']] = None

    def same_decision(self, kind, raw, original):
        if (not original or original['publication'] == 'pending' or original['occurred_on'] != raw['occurred_on']
                or STAGES.get(original['kind']) != kind):
            return False
        same_pair = self.dates.issuperset(_anchors(original, self.top))
        if kind == 'watch':
            return same_pair
        if kind == 'broken':
            return same_pair and original['reference_price'] == raw['reference_price']
        if kind in ('expired', 'invalidated'):
            return self.last_double_id is not None and original['previous_id'] == self.last_double_id
        breakout_key = 'breakdown_on' if self.top else 'breakout_on'
        if original['neckline']['price'] != raw['neckline']['price'] or original[breakout_key] != raw[breakout_key]:
            return False
        if kind == 'candidate':
            return not self.top or original['retest_on'] == raw['retest_on']
        return same_pair

    def advance(self, index, bar, previous_close, market, breakout, original, history_available):
        self.remember(original)
        if (original and original['kind'] == 'high_retry_failed' and self.last_double_id is not None
                and original['previous_id'] == self.last_double_id):
            # 같은 시한의 더블 관찰이 PR #2 실패로 바뀌어도 후속 만료는 같은 사건에 연결한다.
            self.last_double_id = original['id']
        lifecycle = self.lifecycle
        stage = lifecycle.next_stage(index, bar, previous_close, market['events'])
        raw = lifecycle.issue(stage, index, bar, market['events'], breakout['events'], history_available) if stage else None
        if self.top:
            self.retest_on = lifecycle.retest_on
            if lifecycle.peak_failure:
                self.related[lifecycle.peak_failure['id']] = None
        if not raw or stage == 'high_retry_failed':
            # PR #2가 뒤늦게 확인한 실패, 아래쪽 접촉은 당일 근거만 보강한다.
            return dict(self.last, status='maintained', related_event_ids=list(self.related), retest_on=self.retest_on)

        kind = STAGES[stage]
        matching = self.same_decision(kind, raw, original)
        linked = raw['linked_event_id']
        if matching:
            linked = linked or original['linked_event_id'] or original['id']
        self.last_double_id = original['id'] if matching else None
        stamp = raw['occurred_on']
        breakout_on = raw['breakdown_on'] if self.top else raw['breakout_on']
        if not self.top and kind == 'candidate':
            self.retest_on = stamp
        if self.top:
            invalidation = raw['invalidation']
        else:
            invalidation = dict(comparison='lt', price=raw['invalid_below'])
        long_exit = raw.get('long_exit')
        if long_exit:
            source = long_exit['linked_event_id']
            if matching and original['long_exit']:
                source = source or original['long_exit']['linked_event_id'] or original['long_exit']['id']
            long_exit = dict(long_exit, id=source or f'{self.id}:long_exit_caution:{stamp}', linked_event_id=source)

        signal = dict(id=f'{self.id}:{kind}:{stamp}', structure_id=self.id, pattern=self.pattern, kind=kind,
                      label=(TOP_LABELS if self.top else BOTTOM_LABELS).get(kind, raw['label']),
                      occurred_on=stamp, close=raw['close'], reference_price=raw['reference_price'],
                      valid_through=raw['valid_through'], invalidation=invalidation,
                      tests=self.tests, turns=self.turns, neckline=lifecycle.neckline,
                      previous_id=self.last['id'] if self.last else None, linked_event_id=linked,
                      related_event_ids=list(self.related), publication='linked' if linked else raw['publication'],
                      status=raw['status'], breakout_on=breakout_on, retest_on=self.retest_on, long_exit=long_exit,
                      after_surge=self.after_surge, after_drop=self.after_drop)
        self.last = signal
        return signal


class TripleTracker:
    def __init__(self, top):
        self.top = top
        self.gap = (MIN_HIGH_GAP_BARS, MAX_HIGH_GAP_BARS) if top else (MIN_LOW_GAP_BARS, MAX_LOW_GAP_BARS)
        self.swing_key = 'swing_highs' if top else 'swing_lows'
        self.double = chart_structure.StructureTracker(self.swing_key, double_top._observe if top else chart_structure._observe)
        # 두 구간 안에서 일어난 더블 사건만 있으면 세 번째 봉에서 이전 판단을 연결할 수 있다.
        self.history = deque(maxlen=2 * self.gap[1] + 1)
        self.seeds = []
        self.eligible_from = 0
        self.active = None

    def observe(self, index, bars, market):
        day, bar = market['date'], bars[index]
        indices = self.double.indices
        swings = market['details']['market'][self.swing_key]
        if swings and swings[-1]['confirmed_on'] == day:
            first = {key: swings[-1][key] for key in ('price', 'date', 'confirmed_on')}
            if indices[first['date']] >= self.eligible_from:
                self.seeds.append(Formation(first, indices[first['date']]))
        self.seeds = [s for s in self.seeds if index - s.start <= self.gap[1] and not s.lost(self.top, bar)]
        for seed in self.seeds:
            turn = seed.next_turn(self.top, index, bars, self.gap)
            if turn is None:
                continue
            point = _point(bar, bar.high if self.top else bar.low)
            if seed.second is None:
                seed.second, seed.first_turn, seed.start = point, turn, index
            else:
                # 같은 날 여러 조합이 성립하면 가장 이른 확정 스윙을 선택하고 겹친 조합을 닫는다.
                prior_rows = self.double.rows[indices[seed.first['date']]:index]
                self.active = TriplePattern(self.top, seed, point, turn, prior_rows, self.history)
                self.seeds.clear()
                break

    def advance(self, index, bars, market, breakout, context, history_available):
        original = self.double.advance(index, bars, market, breakout, context, history_available)['signal']
        if original and original['status'] != 'maintained':
            self.history.append(original)
        if self.active is None:
            self.observe(index, bars, market)
        if self.active is None:
            return None
        signal = self.active.advance(index, bars[index], bars[index - 1].close, market, breakout, original, history_available)
        if signal['status'] == 'ended':
            self.eligible_from = index + 1
            self.active = None
        return signal


def build_timeline(frame, versions=(), *, history_available=True):
    """마감된 입력을 한 번 준비하고 방향별 현재 상태와 당일 독립 사건을 함께 돌려준다."""
    trackers = (TripleTracker(top=False), TripleTracker(top=True))
    bars, rows = [], []
    for index, bar, market, breakout, context in chart_structure.iter_structure_inputs(frame, versions):
        bars.append(bar)
        signals = []
        for tracker in trackers:
            signal = tracker.advance(index, bars, market, breakout, context, history_available)
            if signal is not None:
                signals.append(signal)
        events = [s for s in signals if s['status'] != 'maintained' and s['publication'] == 'independent']
        rows.append(dict(date=market['date'], signals=signals, events=events, context=context))
    return rows


def response_for_date(day, now=None):
    return chart_structure.structure_response(day, now, dashboard.feature_flags.ENABLE_TRIPLE_STRUCTURE_SIGNALS,
                                              build_timeline, multiple=True)
