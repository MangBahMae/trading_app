"""네 구간의 마감 종가가 완만하게 돌아서는 모습을 관찰하고 기존 넥라인 상태기로 후속 봉을 추적한다."""
from collections import deque
from math import isclose

from app.services import chart_structure, double_top, triple_structure

# 데이터 재생 전에 정한 일봉 실험값. 인접 구간은 시작·끝 종가 하나만 공유한다.
PHASE_BARS = 4
PHASES = ('trend', 'slowing', 'flat', 'turn')
WINDOW = len(PHASES) * PHASE_BARS + 1
MIN_TREND_PCT = 3.
MIN_SLOW_RATIO = .10
MAX_SLOW_RATIO = .70
MAX_FLAT_PCT = 1.
MIN_TURN_PCT = 2.
MIN_DIRECTIONAL_STEPS = 3
MAX_SINGLE_STEP_SHARE = .60

BOTTOM_LABELS = dict(watch='롱 관찰 · 둥근 바닥 형성', confirmed='둥근 바닥 구조 확인 · 경계 종가 돌파',
                     candidate='롱 후보 · 둥근 바닥 경계 재시험 지지', broken='둥근 바닥 실패 · 형성 저점 이탈',
                     false_break='둥근 바닥 돌파 실패 · 경계 아래 마감', invalidated='둥근 바닥 롱 후보 무효',
                     expired='둥근 바닥 추적 만료')
TOP_LABELS = dict(watch='숏 관찰 · 둥근 천장 형성', confirmed='둥근 천장 구조 확인 · 경계 종가 이탈',
                  candidate='숏 후보 · 둥근 천장 경계 재시험 저항', broken='둥근 천장 실패 · 형성 고점 돌파',
                  false_break='둥근 천장 이탈 실패 · 경계 종가 회복', invalidated='둥근 천장 숏 후보 무효',
                  expired='둥근 천장 추적 만료')


def _at_least(value, threshold):
    return value >= threshold or isclose(value, threshold, rel_tol=1e-12)


def _distributed(prices, direction):
    steps = [direction * (right - left) for left, right in zip(prices, prices[1:])]
    net = sum(steps)
    return (net > 0 and sum(step > 0 for step in steps) >= MIN_DIRECTIONAL_STEPS
            and _at_least(net * MAX_SINGLE_STEP_SHARE, max(abs(s) for s in steps)))


def _phases(window, top):
    """봉 하나의 급반전 대신, 방향 진행·감속·가운데 체류·반대 진행이 모두 있는지 본다."""
    closes = [float(b.close) for b in window]
    groups = [closes[i:i + PHASE_BARS + 1] for i in range(0, WINDOW - 1, PHASE_BARS)]
    changes = [100 * (g[-1] - g[0]) / g[0] for g in groups]
    sign = 1 if top else -1
    trend, slow, turn = sign * changes[0], sign * changes[1], -sign * changes[3]
    if not (_at_least(trend, MIN_TREND_PCT) and _at_least(turn, MIN_TURN_PCT)
            and _at_least(slow, trend * MIN_SLOW_RATIO) and _at_least(trend * MAX_SLOW_RATIO, slow)):
        return None
    flat = groups[2]
    extreme = max if top else min
    spread = 100 * (max(flat) - min(flat)) / min(flat)
    if extreme(flat) != extreme(closes) or not _at_least(MAX_FLAT_PCT, spread):
        return None
    if not all(_distributed(group, direction) for group, direction in
               ((groups[0], sign), (groups[1], sign), (groups[3], -sign))):
        return None
    dates = [b.open_time.date().isoformat() for b in window[::PHASE_BARS]]
    return [dict(stage=name, start_on=dates[i], end_on=dates[i+1],
                 start_price=g[0], end_price=g[-1], change_pct=change)
            for i, (name, g, change) in enumerate(zip(PHASES, groups, changes, strict=True))]


class _Ceiling(double_top.DoubleTop):
    @property
    def ceiling(self):
        # 재시도 고점의 유사도 허용 폭은 둥근 천장의 고정 무효 가격에 덧붙이지 않는다.
        return self.first['price']


def _point(bar, field):
    return dict(date=bar.open_time.date().isoformat(), price=float(getattr(bar, field)))


class _Pattern:
    def __init__(self, window, top, phases):
        self.top = top
        self.pattern = 'rounded_top' if top else 'rounded_bottom'
        self.phases = phases
        self.start = phases[0]['start_on']
        self.detected = phases[-1]['end_on']
        self.detected_close = phases[-1]['end_price']
        self.id = f"{self.pattern.replace('_', '-')}:BTCUSDT:1d:{self.start}:{self.detected}"
        point_bar = max(window, key=lambda b: b.high) if top else min(window, key=lambda b: b.low)
        self.extreme = _point(point_bar, 'high' if top else 'low')
        self.neck = _point(window[0], 'low' if top else 'high')
        engine = _Ceiling if top else chart_structure.DoubleBottom
        self.lifecycle = engine(self.extreme, self.neck, _point(window[-1], 'close'), False)
        self.last = None
        self.candidate_ids = set()

    def candidate_matches(self, originals, rise_events, breakout_events, day, break_day, retest_day):
        """같은 방향·확인일·접촉일·발행일·가격까지 대조한 원본만 공유한다."""
        kind = 'short_candidate' if self.top else 'long_candidate'
        price = self.neck['price']
        valid = []
        for event in breakout_events:
            if (event['type'] != kind or event['confirmed_date'] != day or event['retest_date'] != retest_day
                    or not all(event[key] == price for key in ('retest_bottom', 'retest_top', 'bottom', 'top'))):
                continue
            same_break = event['breakout_date'] == break_day and event['breakout_bottom'] == event['breakout_top'] == price
            # 이탈 뒤 종가 회복을 거친 롱은 원래 하향 이탈일 대신 상향 회복 단계를 대조한다.
            reclaim = not self.top and any(step['type'] == 'breakdown_failed' and step['date'] == break_day
                                           and step['bottom'] == step['top'] == price and step['close'] > price
                                           for step in event['steps'])
            if same_break or reclaim:
                valid.append(event['id'])
        if self.top:
            valid.extend(e['id'] for e in rise_events if e['kind'] == 'support_retest_short'
                         and e['source'] == 'swing_low' and e['date'] == day and e['price'] == price
                         and e['break_date'] == break_day and e['touch_date'] == retest_day)
        for original in originals:
            if not original or original.get('publication') == 'pending':
                continue
            kind = original['kind']
            if kind not in ('candidate', 'neckline_retest_short' if self.top else 'neckline_retest'):
                continue
            original_touch = original['occurred_on'] if kind == 'neckline_retest' else original.get('retest_on')
            if (original['occurred_on'] == day and original['neckline']['price'] == price
                    and (original.get('breakdown_on') or original.get('breakout_on')) == break_day
                    and original_touch == retest_day
                    and (not original['linked_event_id'] or original['linked_event_id'] in valid)):
                valid.append(original['id'])
        return list(dict.fromkeys(valid))

    def advance(self, index, bars, market, breakout, originals, history_available):
        bar = bars[index]
        # 기존 상태기의 대칭·비대칭 종가 판정, 접촉, 실패·8봉 시한을 그대로 사용한다.
        # 더블탑만의 PR #2 고점 재시도 실패 승격은 둥근 구조에 적용하지 않는다.
        stage = self.lifecycle.next_stage(index, bar, bars[index-1].close, ())
        if stage is None:
            touch = self.lifecycle.retest_on if self.top else self.last['retest_on']
            return dict(self.last, status='maintained', retest_on=touch)
        raw = self.lifecycle.issue(stage, index, bar, (), (), history_available)
        kind, day = triple_structure.STAGES[stage], raw['occurred_on']
        break_day = raw.get('breakdown_on') or raw.get('breakout_on')
        touch = self.lifecycle.retest_on if self.top else (day if kind == 'candidate' else None)
        if not self.top and self.last and self.last['retest_on']:
            touch = self.last['retest_on']
        ids = []
        if kind == 'candidate':
            ids = self.candidate_matches(originals, market['events'], breakout['events'], day, break_day, touch)
            self.candidate_ids.update(ids)
        elif kind in ('expired', 'invalidated') and self.candidate_ids:
            ids = [e['id'] for e in breakout['events'] if e['type'] == kind
                   and self.candidate_ids.intersection(e['linked_ids'])]
            ids.extend(e['id'] for e in originals if e and e['kind'] == kind
                       and e['occurred_on'] == day and e['previous_id'] in self.candidate_ids)
        linked = ids[0] if ids else None
        long_exit = raw.get('long_exit')
        if long_exit:
            source = next((e['id'] for e in breakout['events'] if e['type'] == 'long_exit'
                           and e['confirmed_date'] == e['breakout_date'] == day
                           and e['breakout_bottom'] == e['breakout_top'] == e['bottom'] == e['top'] == self.neck['price']), None)
            if not source:
                source = next((e['id'] for e in market['events'] if e['kind'] == 'support_break'
                               and e['source'] == 'swing_low' and e['price'] == self.neck['price']), None)
            if not source:
                source = next((e['long_exit']['id'] for e in originals if e and e.get('long_exit')
                               and e['long_exit']['occurred_on'] == day and not e['long_exit']['linked_event_id']
                               and e['neckline']['price'] == self.neck['price']), None)
            long_exit = dict(long_exit, id=f'{self.id}:long_exit:{day}', linked_event_id=source)
        invalid = raw['invalidation'] if self.top else dict(comparison='lt', price=raw['invalid_below'])
        self.last = dict(id=f'{self.id}:{kind}:{day}', structure_id=self.id, pattern=self.pattern, kind=kind,
                         label=(TOP_LABELS if self.top else BOTTOM_LABELS)[kind], occurred_on=day,
                         close=raw['close'], reference_price=raw['reference_price'], valid_through=raw['valid_through'],
                         invalidation=invalid, formation_start=self.start, detected_on=self.detected,
                         detected_close=self.detected_close, extreme=self.extreme, neckline=self.neck, phases=self.phases,
                         breakout_on=break_day, retest_on=touch, previous_id=self.last['id'] if self.last else None,
                         linked_event_id=linked, related_event_ids=ids[1:], long_exit=long_exit,
                         publication='linked' if linked else raw['publication'], status=raw['status'])
        return self.last


class RoundedTracker:
    def __init__(self, top):
        self.top = top
        self.active = None
        self.eligible_from = 0
        self.retry_tests = deque(maxlen=2 * WINDOW)

    def shares_flat_tests(self, window, phases):
        """같은 방향의 이전 사건 중 평탄 구간과 실제 시험일·시험가가 겹치는 구조만 제외한다."""
        flat = window[2 * PHASE_BARS:3 * PHASE_BARS + 1]
        wick = [b.high if self.top else b.low for b in flat]
        lower, upper = min(wick), max(wick)
        left, right = phases[2]['start_on'], phases[2]['end_on']
        return any(
            points[0]['date'] >= phases[0]['start_on']
            and any(left <= p['date'] <= right for p in points)
            and all(lower <= p['price'] <= upper for p in points)
            for points in self.retry_tests
        )

    def advance(self, index, bars, market, breakout, context, history_available, originals=()):
        if index and (bars[index].open_time.date() - bars[index-1].open_time.date()).days != 1:
            self.active, self.eligible_from = None, index
            self.retry_tests.clear()
        for original in originals:
            if original and original['status'] == 'new' and original['kind'] in ('watch', 'high_retry', 'low_retry'):
                side = 'high' if self.top else 'low'
                tests = original['tests'] if 'tests' in original else (original['first_' + side], original['retry_' + side])
                self.retry_tests.append(tests)
        if self.active is None:
            start = index + 1 - WINDOW
            if start < self.eligible_from:
                return None
            window = bars[start:index+1]
            phases = _phases(window, self.top)
            if phases is None or self.shares_flat_tests(window, phases):
                return None
            # 관찰과 종가 확인을 분리한다. 이미 왼쪽 경계를 통과한 형성 창은 새로 열지 않는다.
            boundary = window[0].low if self.top else window[0].high
            if any((b.close < boundary if self.top else b.close > boundary) for b in window[1:]):
                return None
            self.active = _Pattern(window, self.top, phases)
        signal = self.active.advance(index, bars, market, breakout, originals, history_available)
        if signal['status'] == 'ended':
            self.active, self.eligible_from = None, index + 1
        return signal


def build_timeline(frame, versions=(), *, history_available=True):
    """실제 통합 경로처럼 동일한 마감봉·기존 구조 사건을 공유해 독립/연결 사건을 구분한다."""
    trackers = [(RoundedTracker(top), triple_structure.TripleTracker(top)) for top in (False, True)]
    rows, bars = [], []
    for index, bar, market, breakout, context in chart_structure.iter_structure_inputs(frame, versions):
        bars.append(bar)
        signals = []
        for tracker, previous in trackers:
            triple = previous.advance(index, bars, market, breakout, context, history_available)
            originals = (previous.double.rows[-1]['signal'], triple)
            signal = tracker.advance(index, bars, market, breakout, context, history_available, originals)
            if signal:
                signals.append(signal)
        events = [s for s in signals if s['status'] != 'maintained' and s['publication'] == 'independent']
        rows.append(dict(date=market['date'], signals=signals, events=events, context=context))
    return rows
