"""통합 사건을 원본 발행 기록에 연결하고 해당 날짜의 OHLC·도형 좌표·기한을 직접 대조한다."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import isclose

from app.services import chart_structure, dashboard, rapid_drop_signals as drop, triple_structure


OUTCOMES = ('pass', 'failed', 'insufficient', 'not_applicable')


class Ledger:
    def __init__(self):
        self.rules = defaultdict(Counter)
        self.examples = {}
        self.failures = []

    def record(self, day, rule, result):
        state = ('pass' if result else 'failed') if not isinstance(result, str) else result
        self.rules[rule][state] += 1
        if state == 'pass':
            self.examples.setdefault(rule, day)
        if state == 'failed':
            self.failures.append(dict(date=day, rule=rule))

    def report(self, count):
        counts = sum(self.rules.values(), Counter())
        return dict(unique_events=count, counts={key: counts[key] for key in OUTCOMES},
                    rules={key: dict(sorted(value.items())) for key, value in sorted(self.rules.items())},
                    examples=dict(sorted(self.examples.items())), failures=self.failures)


def _same(left, right):
    return left is not None and right is not None and isclose(left, right, rel_tol=1e-10, abs_tol=1e-8)


def _bounds(version, day):
    if version['kind'] != 'trend':
        return version['bottom'], version['top']
    first, last = (date.fromisoformat(version[k]) for k in ('time1', 'time2'))
    span = (last - first).days
    offset = (date.fromisoformat(day) - first).days
    value = version['price1'] + (version['price2'] - version['price1']) * offset / span if span else version['price1']
    return value, value


def _conflict_checks(row, close, rise, breakout, structures, falling, records, ledger):
    """충돌일의 대표 ID마다 당일 원본 활성 목록과 원본의 종가 종료 조건을 독립적으로 확인한다."""
    day = row['date']
    active = defaultdict(list)
    resolved_touches = set()

    def add(event, direction, valid_price=None, until=None, ema=None):
        active[event['id']].append((direction, valid_price, until, ema))

    # PR2 후보는 기한 없이 원본 지지 회복까지 유지된다. EMA 거부 해제는 당일 EMA와 비교한다.
    drawings = rise['details']['drawings']
    levels = {(v['version'], v['kind'] == 'resistance'): v for v in drawings['levels']}
    for s in rise['details']['market']['active_watches']:
        add(s, 'short', close <= s['watch_breakout'])
    for s in drawings['active_shorts']:
        resistance = s['kind'] == 'resistance_rejected'
        level = levels.get((s['version'], resistance), {})
        dynamic = s['source'] in ('EMA50', 'EMA200')
        price = level.get('current_price' if dynamic else 'top')
        holds = None if price is None else (close <= price if resistance else close < price)
        add(s, 'short', holds, ema=price if dynamic else None)
    for e in rise['events']:
        if e.get('lifecycle') in ('invalidated', 'released'):
            continue
        if e['kind'] == 'support_reclaimed':
            resolved_touches.add(e.get('related'))
            add(e, 'long')
        elif e['kind'] == 'support_retest_touch':
            add(e, 'short')

    for e in (*breakout['events'], *breakout['active']):
        kind = e['type']
        if kind == 'breakdown_failed':
            resolved_touches.update(s['id'] for s in e['steps'] if s['type'] == 'retest_below' and s['date'] == day)
        if kind in ('breakout_up', 'returned_above', 'breakdown_failed', 'long_candidate'):
            side = 'long'
        elif kind in ('break_down', 'retest_below', 'breakout_failed', 'reclaim_failed', 'short_candidate'):
            side = 'short'
        else:
            continue
        boundary = until = None
        if kind in ('long_candidate', 'short_candidate'):
            boundary = close >= e['current_bottom'] if side == 'long' else close < e['current_top']
            until = (date.fromisoformat(e['confirmed_date']) + timedelta(days=8)).isoformat()
        add(e, side, boundary, until)
    for s in structures:
        if not s or s['status'] == 'ended':
            continue
        top = 'top' in s['structure_id'].split(':')[0]
        stop = s.get('invalidation') or {'price': s['invalid_below'], 'comparison': 'lt'}
        price = stop['price']
        holds = {'lt': close >= price, 'gt': close <= price, 'gte': close < price}[stop['comparison']]
        add(s, 'short' if top else 'long', holds, s['valid_through'])

    anchors = {a['id']: a for a in falling['active_anchors']}
    for e in (*falling['signals'], *falling['maintained_candidates']):
        if e['type'] not in drop.CANDIDATE_TYPES:
            continue
        anchor = anchors.get(e['anchor_id'])
        valid = None
        if anchor:
            floors = [anchor['bottom'], e['reaction_low']]
            if anchor['source'] == 'manual':
                floors.append(anchor['initial_low'])
            valid = close >= max(floors)
        until = date.fromisoformat(e['anchor_day']) + timedelta(days=drop.config().max_age)
        add(e, 'long', valid, until.isoformat())

    for touch in resolved_touches:
        active.pop(touch, None)
    ids = {s['id']: s for s in row['signals']}
    sides = set()
    for identity in row['decision']['event_ids']:
        s = ids.get(identity)
        side = s['direction'] if s else 'unknown'
        origins = [entry for entry in active.get(identity, ()) if entry[0] == side]
        ledger.record(day, 'conflict_current_id_' + side, bool(origins))
        if not origins:
            continue
        sides.add(side)
        if s['occurred_on'] == day:
            continue
        matches = [m for alias in s['source_ids'] for m in active.get(alias, ()) if m[0] == side]
        gates = [v for _, v, _, _ in matches if v is not None]
        candidate = s['stage'] in ('long_candidate', 'short_candidate')
        rule = 'conflict_maintained_candidate' if candidate else 'conflict_maintained_observation'
        ledger.record(day, rule + '_price', all(gates) if gates else 'insufficient' if candidate else 'not_applicable')
        limits = [v for _, _, v, _ in matches if v]
        if candidate:
            origins_at_issue = [r for alias in s['source_ids'] for r in records[alias] if r[2] == s['occurred_on']]
            limits.extend(d.isoformat() for d in _candidate_deadlines(origins_at_issue))
        ledger.record(day, rule + '_deadline', day <= min(limits) if limits else 'not_applicable')
        for value in {ema for _, _, _, ema in matches if ema is not None}:
            boundaries = [part.split(' · ')[-1] for part in (s.get('invalidation') or '').split(' / ')]
            ledger.record(day, 'conflict_displayed_ema_boundary',
                          f'종가 {value:g} 초과' in boundaries)
    ledger.record(day, 'conflict_two_live_sides', sides == {'long', 'short'})


def _originals(frame, versions, conflicts=None, ledger=None, rounded_days=None):
    """원본 엔진 기록에서 ID·날짜와 가격을 얻는다. 통합 판정이나 통합 가격 수식은 호출하지 않는다."""
    records = defaultdict(list)

    def save(source, kind, day, event, price=(), aliases=()):
        for identity in (event['id'], *aliases):
            records[identity].append((source, kind, day, event, price))

    levels = [drop.engine().Level(v['key'], v['bottom'], v['top'], date.fromisoformat(v['known_from']),
                                  date.fromisoformat(v['through']), v.get('support_id'))
              for v in versions if v['kind'] in ('zone', 'horizontal')]
    cfg = drop.config()
    observations = drop.daily_observations(frame, levels, cfg)
    projected = drop.project_observations(observations, cfg, include_history=False)
    trackers = [triple_structure.TripleTracker(top=False), triple_structure.TripleTracker(top=True)]
    rounded = []
    if dashboard.feature_flags.ENABLE_ROUNDED_STRUCTURE:
        from app.services import rounded_structure
        rounded = [rounded_structure.RoundedTracker(top) for top in (False, True)]
    bars = []
    for index, bar, rise, breakout, context in chart_structure.iter_structure_inputs(frame, versions, drop_observations=observations):
        day = rise['date']
        bars.append(bar)
        for e in rise['events']:
            price = e['watch_breakout'] if e['kind'] == 'high_watch_released' else e.get('price', e.get('first_peak'))
            save('rise', e['kind'], day, e, (price,))
        for e in breakout['events']:
            save('breakout', e['type'], day, e, (e.get('bottom'), e.get('top')))
        structures = []
        for side, tracker in enumerate(trackers):
            triple = tracker.advance(index, bars, rise, breakout, context, True)
            family = [tracker.double.rows[-1]['signal'], triple]
            if rounded:
                cur = rounded[side].advance(index, bars, rise, breakout, context, True, family)
                family.append(cur)
                if cur and rounded_days is not None:
                    rounded_days[(day, cur['id'])] = cur
            for signal in family:
                structures.append(signal)
                if not signal or signal['occurred_on'] != day:
                    continue
                source = signal['structure_id'].split(':')[0]
                save(source, signal['kind'], day, signal, (signal['reference_price'],))
                if signal.get('long_exit'):
                    child = dict(signal, id=signal['long_exit']['id'])
                    save(source, 'long_exit', day, child, (signal['reference_price'],))
        original = projected[day]
        if conflicts and day in conflicts:
            _conflict_checks(conflicts[day], bar.close, rise, breakout, structures, original, records, ledger)
        raw = {e['id']: e for e in original['raw_events']}
        for e in original['signals']:
            ref = e['reference']
            price = ref['price'] if ref['price'] is not None else ref['bottom']
            family = e['event_ids'][:1]
            event = dict(e, raw=raw.get(family[0]) if family else None)
            save('rapid_drop', e['type'], day, event, (price,), family)
        for e in original['active_anchors']:
            if e['day'] == day:
                save('rapid_drop', 'anchor', day, e, (e['reference_price'],))
    return records


class Prices:
    def __init__(self, frame, versions):
        self.bars = list(frame.itertuples(index=False))
        self.days = [b.open_time.date().isoformat() for b in self.bars]
        self.index = {d: i for i, d in enumerate(self.days)}
        self.versions = {v['key']: v for v in versions}

    def at(self, day):
        return self.bars[self.index[day]]

    def previous(self, day):
        i = self.index[day]
        return self.bars[i - 1] if i else None

    def short_retest(self, opening, touch, day, prices):
        if not opening or not touch or not opening < touch <= day:
            return False
        probe, bar = self.at(touch), self.at(day)
        previous_probe = self.previous(touch)
        former = self.previous(day)
        if not previous_probe or not former:
            return False
        prior_level = prices(previous_probe.open_time.date().isoformat())[0]
        return (previous_probe.close < prior_level and probe.open <= prices(touch)[0] <= probe.high
                and bar.close < prices(day)[0] and bar.close < former.close)


def _structure(p, kind, day, e, original):
    top = 'top' in e['structure_id'].split(':')[0]
    tests = e.get('tests') or [e['first_high' if top else 'first_low'], e['retry_high' if top else 'retry_low']]
    anchors = [point['date'] for point in tests]
    field, extremum = ('low', min) if top else ('high', max)
    turning = []
    for first, second in zip(anchors, anchors[1:]):
        between = p.bars[p.index[first] + 1:p.index[second]]
        if not between:
            yield 'structure_anchor_order', False
            return
        turning.append(extremum(getattr(b, field) for b in between))
    neck = extremum(turning)
    yield 'neckline_from_intervening_bars', _same(neck, e['neckline']['price']) and _same(getattr(p.at(e['neckline']['date']), field), neck)
    yield 'test_extremes_and_dates', (anchors[-1] <= day and tests[0]['date'] < tests[0]['confirmed_on'] <= day
        and all(_same(point['price'], getattr(p.at(point['date']), 'high' if top else 'low')) for point in tests))
    yield from _lifecycle(p, kind, day, e, original, top, neck, anchors[-1], tests[0]['price'])


def _rounded(p, kind, day, e, original):
    from research.integration_audit.rounded import LIMITS, SIZE, _measure
    start, detected = e['formation_start'], e['detected_on']
    window = p.bars[p.index[start]:p.index[detected]+1]
    yield 'rounded_formation_dates', len(window) == SIZE and detected <= day
    if len(window) != SIZE:
        return
    top = e['pattern'] == 'rounded_top'
    geometry, metrics, held = _measure(window, top)
    yield 'rounded_formation_prices', all(geometry.values()) and held
    neck = metrics['boundary']
    extreme = metrics['extreme_price']
    yield 'rounded_neckline_anchor', e['neckline']['date'] == start and _same(neck, e['neckline']['price'])
    yield 'rounded_extreme_anchor', (start <= e['extreme']['date'] <= detected and _same(extreme, e['extreme']['price'])
                                     and _same(getattr(p.at(e['extreme']['date']), 'high' if top else 'low'), extreme))
    yield 'rounded_issued_close', _same(e['close'], p.at(day).close) and _same(e['detected_close'], p.at(detected).close)
    if kind in LIMITS:
        yield 'rounded_stage_deadline', e['valid_through'] == (date.fromisoformat(day) + timedelta(days=LIMITS[kind])).isoformat()
    yield from _lifecycle(p, kind, day, e, original, top, neck, detected, extreme, rounded=True)


def _lifecycle(p, kind, day, e, original, top, neck, observed, initial, *, rounded=False):
    bar, before = p.at(day), p.previous(day)
    opening = e.get('breakout_on') or e.get('breakdown_on')
    ref = neck if opening else initial
    yield 'structure_reference_price', _same(e['reference_price'], ref)
    if kind in ('double_bottom_confirmed', 'double_top_confirmed', 'confirmed', 'long_exit'):
        crossed = before and (before.close >= neck > bar.close if top else before.close <= neck < bar.close)
        yield 'neckline_close_down' if top else 'neckline_close_up', bool(crossed and observed < day)
    elif kind in ('neckline_retest', 'neckline_retest_short', 'candidate'):
        if top:
            yield 'neckline_short_retest', p.short_retest(opening, e.get('retest_on'), day, lambda _: (neck, neck))
        else:
            yield 'neckline_long_retest', bool(opening and opening < day and bar.low <= neck <= bar.high and bar.close >= neck
                                               and (not rounded or e['retest_on'] == day))
    elif kind in ('invalidated', 'false_break', 'false_breakdown', 'false_breakout'):
        yield 'neckline_invalidated_short' if top else 'neckline_invalidated_long', bar.close >= neck if top else bar.close < neck
    elif kind in ('broken', 'low_broken', 'high_broken'):
        ceiling = ref if rounded else ref * 1.01
        yield 'formation_invalidated', bar.close > ceiling if top else bar.close < ref
    elif kind == 'expired':
        prior = [r[3] for r in original.get(e['previous_id'], ()) if r[0] == e['structure_id'].split(':')[0]]
        if not prior or not prior[0]['valid_through']:
            yield 'structure_expiry', 'insufficient'
        else:
            previous = prior[0]
            origin = observed if previous['kind'] in ('high_retry', 'high_retry_failed', 'low_retry', 'watch') else previous['occurred_on']
            limit = 12 if origin == observed else 8
            yield 'structure_expiry', (p.index[day] == p.index[origin] + limit + 1
                and p.previous(day).open_time.date().isoformat() == previous['valid_through'])


def _breakout(p, kind, day, e):
    version = p.versions.get(e['version_id'])
    if not version:
        yield 'drawing_version', 'insufficient'
        return
    if kind in ('version_replaced', 'version_ended'):
        yield 'drawing_version_end', p.previous(day).open_time.date().isoformat() == version['through']
        return
    lo, hi = _bounds(version, day)
    yield 'drawing_bounds_at_close', (version['known_from'] <= day <= version['through']
                                       and _same(lo, e['bottom']) and _same(hi, e['top']))
    today, prev = p.at(day), p.previous(day)
    if kind == 'wick_sweep':
        lower_wick = today.low < lo <= min(today.open, today.close)
        upper_wick = today.high > hi >= max(today.open, today.close)
        yield 'one_sided_wick_sweep', lower_wick != upper_wick
        return
    if not prev:
        yield 'previous_close', 'insufficient'
        return
    before_lo, before_hi = _bounds(version, prev.open_time.date().isoformat())
    if kind in ('break_down', 'long_exit'):
        yield 'drawing_close_down', prev.close >= before_lo and today.close < lo
    elif kind == 'breakout_up':
        yield 'drawing_close_up', prev.close <= before_hi and today.close > hi
    elif kind == 'short_candidate':
        yield 'drawing_short_retest', p.short_retest(e['breakout_date'], e['retest_date'], day, lambda d: _bounds(version, d))
    elif kind == 'long_candidate':
        above = [s['date'] for s in e['steps'] if s['type'] in ('breakout_up', 'breakdown_failed')]
        yield 'drawing_long_retest', bool(above and max(above) < day and today.low <= hi and today.high >= lo and today.close >= hi)
    elif kind in ('breakout_failed', 'reclaim_failed', 'breakdown_failed'):
        yield 'drawing_false_break', today.close >= hi if kind == 'breakdown_failed' else today.close < lo
    elif kind in ('expired', 'invalidated'):
        previous = [s for s in e['steps'] if s['date'] >= e['breakout_date'] and s['type'] in (
            'break_down', 'breakout_up', 'breakdown_failed', 'short_candidate', 'long_candidate')]
        if not previous:
            yield 'drawing_end_origin', 'insufficient'
        elif kind == 'expired':
            yield 'drawing_expiry', p.index[day] == p.index[previous[-1]['date']] + 9
        else:
            side = previous[-1]['type']
            yield 'drawing_candidate_invalidation', (side == 'long_candidate' and today.close < lo
                                                      or side == 'short_candidate' and today.close >= hi)


def _rise(p, kind, day, e):
    bar, prev = p.at(day), p.previous(day)
    price = e.get('price')
    version = p.versions.get(e.get('version'))
    if kind == 'high_retry_failed':
        retry = p.at(e['retry_day'])
        yield 'high_retry_failure', (e['first_peak_day'] < e['pullback_day'] < e['retry_day'] < day
            and _same(p.at(e['first_peak_day']).high, e['first_peak']) and _same(retry.low, e['confirmation_below'])
            and bar.close < retry.low)
    elif kind == 'high_watch_released':
        yield 'high_watch_invalidation', bar.close > e['watch_breakout']
    elif kind == 'support_retest_short':
        yield 'support_short_retest', p.short_retest(e.get('break_date'), e.get('touch_date'), day, lambda _: (price, price))
    elif kind in ('support_break', 'trendline_exit_long') and prev:
        old = _bounds(version, prev.open_time.date().isoformat())[0] if version else price
        yield 'support_close_down', prev.close >= old and bar.close < price
    elif kind == 'support_reclaimed':
        ceiling = _bounds(version, day)[1] if version else price
        yield 'support_close_recovery', bar.close >= ceiling
    elif kind == 'resistance_touch':
        yield 'resistance_touch', bar.open <= price <= bar.high and _same(p.at(e['touch_date']).low, e['touch_low'])
    elif kind == 'resistance_rejected':
        floor = p.at(e['touch_date']).low
        yield 'resistance_rejection', (e['touch_date'] < day and _same(floor, e['touch_low'])
                                      and bar.close < min(floor, e['touch_price'], e['current_price']))
    elif kind in ('resistance_broken', 'resistance_watch_released'):
        ceiling = _bounds(version, day)[1] if version else e['current_price']
        yield 'resistance_close_up', bar.close > ceiling
    else:
        yield 'rise_other_rule', 'not_applicable'


def _drop(p, kind, day, e):
    raw = e.get('raw')
    if not raw:
        yield 'rapid_other_rule', 'not_applicable'
        return
    bar = p.at(day)
    anchor = raw.get('anchor_day')
    lo, hi = raw.get('reference_bottom'), raw.get('reference_top')
    if kind in drop.CANDIDATE_TYPES:
        yield 'rapid_candidate_reference', bool(anchor and _same(raw['reference_price'], p.at(anchor).close)
                                               and _same(raw['candidate_reaction_low'], bar.low))
        if kind == 'manual_first_long':
            yield 'rapid_first_support', bool(anchor == day and p.previous(day).close >= lo
                                               and bar.low <= hi and bar.high >= lo and bar.close >= lo)
        else:
            bounce = raw.get('bounce_confirmed_on')
            yield 'rapid_long_retest', (bool(anchor and bounce and anchor < bounce < day) and
                bar.low <= hi and bar.high >= lo and bar.close >= lo and (kind != 'auto_retest_long' or bar.close <= hi))
    elif kind == 'candidate_expired' and raw['terminal_reason'] == 'max_age':
        yield 'rapid_expiry', (date.fromisoformat(day) - date.fromisoformat(anchor)).days == drop.config().max_age + 1
    elif kind == 'candidate_invalidated':
        floors = {'automatic_zone_close_broken': lo, 'candidate_reaction_low_broken': raw['candidate_reaction_low'],
                  'manual_zone_or_first_low_broken': max(lo, p.at(anchor).low) if anchor and lo is not None else None}
        floor = floors.get(raw['terminal_reason'])
        yield 'rapid_candidate_invalidation', bar.close < floor if floor is not None else 'insufficient'
    else:
        yield 'rapid_other_rule', 'not_applicable'


def _candidate_deadlines(matches):
    for source, kind, day, e, _ in matches:
        if source == 'rapid_drop' and kind in drop.CANDIDATE_TYPES and e.get('anchor_day'):
            yield date.fromisoformat(e['anchor_day']) + timedelta(days=drop.config().max_age)
        elif kind in ('long_candidate', 'short_candidate', 'neckline_retest', 'neckline_retest_short', 'candidate'):
            # 돌파·재시험과 구조 후보는 발생봉 다음 8개 일봉 마감까지 표시한다.
            yield date.fromisoformat(day) + timedelta(days=8)


def audit_timeline(frame, rows, versions=()):
    """응답의 신규·종료 사건당 한 번 검사한다. 결과에는 수동 좌표·도형 ID를 포함하지 않는다."""
    p, ledger = Prices(frame, versions), Ledger()
    if rows and not any(v['known_from'] <= rows[-1]['date'] and v['through'] >= rows[0]['date'] for v in versions):
        ledger.record(rows[0]['date'], 'manual_drawing_coordinates', 'insufficient')
    conflicting = {r['date']: r for r in rows if r['decision']['stage'] == 'conflict'}
    rounded_days = {}
    original = _originals(frame, versions, conflicting, ledger, rounded_days)
    seen, examined = set(), set()
    for row in rows:
        for signal in row['signals']:
            day = signal['occurred_on']
            if shape := signal.get('rounded'):
                cur = rounded_days.get((row['date'], shape['event_id']))
                ledger.record(row['date'], 'rounded_current_source', bool(cur and cur['id'] in signal['source_ids']))
                if cur:
                    ledger.record(row['date'], 'rounded_displayed_geometry',
                                  (shape['pattern'], shape['structure_id'], shape['started_on'], shape['detected_on'],
                                   shape['detected_close'], shape['boundary_on'], shape['boundary_price'], shape['extreme'],
                                   shape['phases']) == (cur['pattern'], cur['structure_id'], cur['formation_start'],
                                   cur['detected_on'], cur['detected_close'], cur['neckline']['date'], cur['neckline']['price'],
                                   cur['extreme'], cur['phases']))
                    ledger.record(row['date'], 'rounded_displayed_stage_prices_dates',
                                  (shape['confirmed_on'], shape['retest_on'], shape['issued_close'])
                                  == (cur['breakout_on'], cur['retest_on'], cur['close']))
            key = (signal['id'], day, signal['stage'])
            if key in seen:
                continue
            seen.add(key)
            ids = signal['source_ids']
            canon = [r for r in original.get(signal['id'], ()) if r[2] == day]
            ledger.record(day, 'source_ids_on_issue_date', bool(signal['id'] in ids and canon and
                          all(any(r[2] <= day for r in original.get(alias, ())) for alias in ids) and day <= row['date']))
            matches = [r for alias in ids for r in original.get(alias, ()) if r[2] == day]
            if signal['stage'] in ('long_candidate', 'short_candidate'):
                first_deadline = min(_candidate_deadlines(matches), default=None)
                valid = signal['valid_through']
                ledger.record(day, 'published_candidate_deadline',
                              valid == first_deadline.isoformat() if first_deadline else
                              ('not_applicable' if valid is None else 'failed'))
            boundary = 'top' if signal['direction'] == 'long' else 'bottom'
            prices = [r[3][boundary] for r in canon if r[0] == 'breakout' and r[3][boundary] is not None]
            if not prices:
                prices = [price for r in (canon or matches) for price in r[4] if price is not None]
            if not prices:
                prices = [price for r in matches for price in r[4] if price is not None]
            stated = signal['reference_price']
            ledger.record(day, 'published_reference_price', any(_same(stated, n) for n in prices) if prices
                          else ('failed' if stated is not None else 'not_applicable'))
            for source, kind, _, event, _ in matches:
                check_key = (source, kind, event['id'], day)
                if check_key in examined:
                    continue
                examined.add(check_key)
                if source in ('rise', 'rapid_drop', 'breakout'):
                    check = {'rise': _rise, 'rapid_drop': _drop, 'breakout': _breakout}[source](p, kind, day, event)
                elif source.startswith('rounded-'):
                    check = _rounded(p, kind, day, event, original)
                else:
                    check = _structure(p, kind, day, event, original)
                for rule, outcome in check:
                    ledger.record(day, rule, outcome)
    return ledger.report(len(seen))
