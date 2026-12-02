"""선택한 마감일의 원본 사건을 통합 판정의 단계와 출처로 옮긴다."""
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.services import breakout_retest, rapid_drop_signals, rise_response


@dataclass
class Fact:
    id: str
    source: str
    stage: str
    direction: str
    label: str
    status: str
    day: str
    price: float | None = None
    invalidation: str | None = None
    valid_through: str | None = None
    link: str | None = None
    related: tuple = ()
    raw_ids: tuple = ()
    ends: tuple = ()
    retired: tuple = ()
    evidence: list = field(default_factory=list)
    retest_on: str | None = None
    rounded: dict | None = None
    single_bar: bool = False


def _until(day, limit):
    return (date.fromisoformat(day) + timedelta(days=limit)).isoformat() if day and limit is not None else None


def _boundary(price, comparison):
    return f'종가 {price:g} {comparison}' if price is not None else None


def _fact_values(record, keys):
    return [f'{label} {record[key]}' for key, label in keys if record.get(key) is not None]


def structural(signal, source, day):
    if not signal:
        return
    bottom = source.endswith('bottom')
    side = 'long' if bottom else 'short'
    stages = {
        'low_retry': 'watch', 'high_retry': 'watch', 'high_retry_failed': 'watch', 'watch': 'watch',
        'double_top_confirmed': 'structure', 'double_bottom_confirmed': 'structure', 'confirmed': 'structure',
        'neckline_retest': 'long_candidate', 'neckline_retest_short': 'short_candidate', 'candidate': side + '_candidate',
        'expired': 'expired', 'broken': 'invalidated', 'low_broken': 'invalidated', 'high_broken': 'invalidated',
        'false_break': 'invalidated', 'false_breakout': 'invalidated', 'false_breakdown': 'invalidated', 'invalidated': 'invalidated',
    }
    stage = stages[signal['kind']]
    if signal.get('publication') == 'pending':
        stage = 'unknown'
    invalid = signal.get('invalidation', {})
    comparison = {'gt': '초과', 'gte': '이상', 'lt': '미만'}.get(invalid.get('comparison'), '미만')
    stop = _boundary(invalid.get('price', signal.get('invalid_below')), comparison)
    tests = signal.get('tests') or [signal.get('first_low' if bottom else 'first_high'),
                                    signal.get('retry_low' if bottom else 'retry_high')]
    evidence = [f"{i}차 {'저점' if bottom else '고점'} {point['date']} · {point['price']:g}"
                + (f" · {point['confirmed_on']} 확인" if point.get('confirmed_on') else '')
                for i, point in enumerate(tests, 1) if point]
    for turn in signal.get('turns', ()):
        evidence.append(f"중간 {'고점' if bottom else '저점'} {turn['date']} · {turn['price']:g}")
    neck = signal.get('neckline')
    formation = None
    if source in ('rounded_bottom', 'rounded_top'):
        formation = dict(pattern=source, structure_id=signal['structure_id'], event_id=signal['id'],
                         started_on=signal['formation_start'], detected_on=signal['detected_on'],
                         detected_close=signal['detected_close'], boundary_on=neck['date'],
                         boundary_price=neck['price'], confirmed_on=signal['breakout_on'],
                         retest_on=signal['retest_on'], issued_close=signal['close'],
                         extreme=signal['extreme'], phases=signal['phases'])
    elif neck:
        evidence.append(f"넥라인 {neck['date']} · {neck['price']:g}")
    evidence.extend(_fact_values(signal, [('breakout_on', '돌파·이탈일'), ('breakdown_on', '이탈일'), ('retest_on', '재시험일')]))
    related = [signal.get('previous_id'), *signal.get('related_event_ids', ())]
    if failure := signal.get('peak_failure'):
        related.append(failure['id'])
        evidence.append(f"고점 재시도 실패 확인 {failure['date']}")
    terminal = stage in ('expired', 'invalidated')
    retest_on = signal.get('retest_on')
    if signal['kind'] == 'neckline_retest':
        # 더블바텀 원본에서는 넥라인 지지 재시험과 롱 후보 발행이 같은 봉이다.
        retest_on = signal['occurred_on']
    yield Fact(signal['id'], source, stage, side, signal['label'], signal['status'], signal['occurred_on'],
               price=signal.get('reference_price'), invalidation=stop, valid_through=signal.get('valid_through'),
               link=signal.get('linked_event_id'), related=tuple(related),
               ends=(signal.get('previous_id'),) if terminal else (),
               retired=(signal.get('previous_id'),) if signal['kind'] == 'invalidated' else (), evidence=evidence,
               retest_on=retest_on, rounded=formation)
    exit_event = signal.get('long_exit')
    if exit_event and signal['status'] == 'new' and exit_event['occurred_on'] == day:
        yield Fact(exit_event['id'], source, 'long_exit', 'neutral', exit_event['label'], 'new', day,
                   price=signal.get('reference_price'), link=exit_event.get('linked_event_id'),
                   related=(signal['id'],), evidence=list(evidence))


RISE_STAGES = {
    'high_retry_failed': ('watch', 'short'), 'resistance_rejected': ('watch', 'short'),
    'support_retest_short': ('short_candidate', 'short'), 'trendline_exit_long': ('long_exit', 'neutral'),
    'support_break': ('long_exit', 'neutral'), 'support_retest_touch': ('watch', 'short'),
    'support_reclaimed': ('watch', 'long'), 'resistance_touch': ('watch', 'neutral'),
    'trendline_wick_recovery': ('watch', 'neutral'), 'resistance_broken': ('watch', 'neutral'),
    'rise_start': ('none', 'neutral'), 'high_sideways': ('none', 'neutral'),
}


def _rise_conditions(kind, event, level, watch):
    if kind == 'high_retry_failed':
        return _boundary(event.get('watch_breakout', watch.get('watch_breakout')), '초과')
    if kind == 'support_retest_short':
        return _boundary(level.get('top'), '이상')
    if kind == 'resistance_rejected':
        if level.get('source') in ('EMA50', 'EMA200'):
            return _boundary(level['current_price'], '초과')
        return _boundary(event.get('top', level.get('top')), '초과')
    return None


def _rise_retest(event):
    if event.get('kind') == 'support_retest_touch':
        return event['date']
    if event.get('kind') == 'support_retest_short':
        return event['touch_date']
    if event.get('kind') == 'high_retry_failed':
        return event['retry_day']
    return None


def rising(row, rise_origins=None):
    if not row:
        return
    details = row.get('details', {})
    drawings = details.get('drawings', {})
    # 수동 지지/저항이 같은 버전을 공유한다. 후보의 실제 판정에 해당하는 쪽을 선택한다.
    supports = {l['version']: l for l in drawings.get('levels', ()) if l['kind'] != 'resistance'}
    resistances = {l['version']: l for l in drawings.get('levels', ()) if l['kind'] == 'resistance'}
    active = {a['id']: a for a in drawings.get('active_shorts', ())}
    watches = {w['id']: w for w in details.get('market', {}).get('active_watches', ())}
    today, ended = set(), set()
    for e in row.get('events', ()):
        kind = e['kind']
        ref = e.get('related') or e.get('related_id')
        terminal = e.get('lifecycle') in ('invalidated', 'released') or kind == 'high_watch_released'
        if terminal:
            stage, side = 'invalidated', 'short'
            ended.add(ref)
        elif kind in RISE_STAGES:
            stage, side = RISE_STAGES[kind]
        else:
            continue
        today.add(e['id'])
        level = (resistances if kind == 'resistance_rejected' else supports).get(e.get('version'), {})
        evidence = list(e.get('evidence', ()))
        evidence.extend(_fact_values(e, [('pivot_date', '첫 저점일'), ('first_peak_day', '첫 고점일'),
                                         ('retry_day', '재시도일'), ('break_date', '이탈일'), ('touch_date', '재시험일'),
                                         ('confirmation_below', '밀림 확인 가격'), ('watch_breakout', '관찰 해제 가격')]))
        price = e.get('price', e.get('first_peak'))
        if kind == 'high_watch_released':
            price = e['watch_breakout']
            evidence.extend(_fact_values(e, [('started_on', '최초 관찰일'), ('confirmation_close', '돌파 종가')]))
        yield Fact(e['id'], 'rise', stage, side, rise_response.long_exit_label(e) or e['label'],
                   'ended' if terminal else 'new', e['date'], price=price,
                   invalidation=_rise_conditions(kind, e, level, watches.get(e['id'], {})),
                   related=(ref,), ends=(ref,) if terminal or kind == 'support_reclaimed' else (),
                   retired=(ref,) if terminal and kind in ('support_reclaimed', 'support_candidate_ended') else (),
               evidence=evidence, retest_on=_rise_retest(e) or _rise_retest((rise_origins or {}).get(ref, {})),
               single_bar=stage == 'watch' and kind not in rise_response.ISSUED)
    for state in details.get('lifecycle', ()):
        identity, kind = state['id'], state.get('kind')
        if identity in today or identity in ended or kind not in RISE_STAGES:
            continue
        stage, side = RISE_STAGES[kind]
        snapshot = active.get(identity, {})
        origin = (rise_origins or {}).get(identity, {})
        evidence = _fact_values(state, [('source', '판정 기준'), ('started_on', '최초 발행일')])
        evidence.extend(_fact_values(origin, [('first_peak_day', '첫 고점일'), ('retry_day', '재시도일')]))
        level = (resistances if kind == 'resistance_rejected' else supports).get(snapshot.get('version'), {})
        terminal = state['status'] in ('released', 'invalidated')
        yield Fact(identity, 'rise', 'invalidated' if terminal else stage, side, state.get('reason') or state['label'],
                   'ended' if terminal else state['status'], state.get('ended_on') or state['started_on'],
                   price=snapshot.get('price', origin.get('first_peak')), invalidation=_rise_conditions(kind, {}, level, watches.get(identity, {})),
                   retired=(identity,) if terminal and kind == 'support_retest_short' else (),
                   evidence=evidence, retest_on=_rise_retest(origin))


BREAKOUT_STAGES = {
    'breakout_up': ('watch', 'long'), 'break_down': ('watch', 'short'), 'retest_below': ('watch', 'short'),
    'returned_above': ('watch', 'long'), 'breakout_caution': ('watch', 'neutral'),
    'breakout_failed': ('watch', 'short'), 'reclaim_failed': ('watch', 'short'), 'breakdown_failed': ('watch', 'long'),
    'wick_sweep': ('watch', 'neutral'), 'long_exit': ('long_exit', 'neutral'),
    'long_candidate': ('long_candidate', 'long'), 'short_candidate': ('short_candidate', 'short'),
    'invalidated': ('invalidated', 'neutral'), 'expired': ('expired', 'neutral'),
    'version_replaced': ('invalidated', 'neutral'), 'version_ended': ('expired', 'neutral'),
}


def breakouts(row):
    if not row:
        return
    # active에는 선택일의 추세선 경계가 있다. 같은 ID의 당일 발행은 한 번만 투영한다.
    selected = {e['id']: e for e in row.get('events', ())}
    selected.update((e['id'], e) for e in row.get('active', ()))
    for e in selected.values():
        kind = e['type']
        if kind not in BREAKOUT_STAGES:
            continue
        stage, side = BREAKOUT_STAGES[kind]
        steps = e.get('steps', ())
        parents = [s for s in steps if s['id'] != e['id']]
        ends = retired = ()
        if kind == 'breakdown_failed':
            # 한 봉에서 아래쪽 접촉 뒤 상단을 회복하면 접촉은 이력으로만 남는다.
            ends = tuple(s['id'] for s in parents if s['type'] == 'retest_below' and s['date'] == e['confirmed_date'])
        if stage in ('invalidated', 'expired'):
            # 현 시도의 후보/관찰만 닫는다. 새 시도가 상속한 예전 steps는 해제 대상이 아니다.
            last = max((i for i, s in enumerate(parents)
                        if s['id'] == e.get('attempt_id') or s['type'] == 'breakdown_failed'), default=0)
            current = parents[last:]
            if current:
                previous = next((s for s in reversed(current) if s['type'] in ('short_candidate', 'long_candidate')), current[-1])
                side = BREAKOUT_STAGES.get(previous['type'], ('watch', 'neutral'))[1]
                ends = (previous['id'],)
                if previous['type'] in ('long_candidate', 'short_candidate'):
                    retired = ends
                    if kind == 'version_ended':
                        # 열린 후보는 PR #2의 support_candidate_ended와 같은 원본 ID로 무효 처리된다.
                        stage = 'invalidated'
        lo, hi = e.get('current_bottom', e.get('bottom')), e.get('current_top', e.get('top'))
        price = e.get('top') if side == 'long' else e.get('bottom')
        invalidation = None
        if stage == 'short_candidate':
            invalidation = _boundary(hi, '이상')
        elif stage == 'long_candidate':
            invalidation = _boundary(lo, '미만')
        valid = None
        if stage.endswith('_candidate'):
            valid = _until(e['confirmed_date'], breakout_retest.CANDIDATE_DISPLAY_BARS)
        elif kind in ('break_down', 'breakout_up', 'breakdown_failed'):
            valid = _until(e['confirmed_date'], breakout_retest.RETEST_WAIT_BARS)
        elif kind in ('retest_below', 'breakout_caution', 'returned_above'):
            start = next((s['date'] for s in reversed(parents) if s['type'] == 'breakdown_failed'), e.get('breakout_date'))
            valid = _until(start, breakout_retest.RETEST_WAIT_BARS)
        evidence = list(e.get('evidence', ()))
        evidence.extend(_fact_values(e, [('drawing_id', '도형'), ('version_id', '버전'), ('breakout_date', '돌파·이탈일'),
                                          ('retest_date', '재시험일')]))
        yield Fact(e['id'], 'breakout', stage, side, e['label'], e['status'], e['confirmed_date'], price,
                   invalidation, valid, related=tuple(e.get('linked_ids', ())), ends=ends, retired=retired, evidence=evidence,
                   retest_on=e.get('retest_date'))


DROP_WATCHES = {
    'brake_watch', 'support_recovery_trap', 'recovery_observed', 'wick_recovery',
    'retest_watch', 'strong_recovery_observed', 'acceleration_warning',
}


def falling(row, day):
    if not row:
        return
    anchors = {a['id']: a for a in row.get('active_anchors', ())}
    represented = set()
    for status, collection in [('new', 'signals'), ('maintained', 'maintained_candidates')]:
        for e in row.get(collection, ()):
            kind = e['type']
            ends = ()
            if kind in rapid_drop_signals.CANDIDATE_TYPES:
                stage, side = 'long_candidate', 'long'
            elif kind in ('candidate_invalidated', 'candidate_replaced', 'candidate_expired'):
                stage, side = ('expired' if kind == 'candidate_expired' else 'invalidated'), 'long'
                ends = tuple(e.get('previous_candidate_ids', ()))
            elif kind in DROP_WATCHES:
                stage, side = 'watch', 'neutral'
            else:
                continue
            ref = e.get('reference', {})
            price = ref.get('price') if ref.get('price') is not None else ref.get('bottom')
            evidence = list(e.get('evidence', ()))
            if price is None:
                evidence.append('고정 기준 가격 없음 · 속도 변화' if kind == 'acceleration_warning' else '당시 가격 지지대 미확인')
            evidence.extend(_fact_values(e, [('anchor_day', '기준일'), ('reaction_low', '반응 봉 저가')]))
            evidence.extend(_fact_values(ref, [('bottom', '기준 하단'), ('top', '기준 상단')]))
            original = tuple(e.get('event_ids', ()))
            related = (*e.get('previous_candidate_ids', ()), *original[1:], e.get('anchor_id'))
            represented.add(e.get('anchor_id'))
            if stage == 'long_candidate':
                anchor = anchors.get(e.get('anchor_id'), {})
                floors = [e.get('reaction_low'), ref.get('bottom')]
                if ref.get('source') == 'manual_support':
                    floors.append(anchor.get('initial_low'))
                    evidence.append('수동 지지 버전 교체·종료 시 후보 추적 종료')
                invalid = _boundary(max((p for p in floors if p is not None), default=None), '미만')
                valid = _until(e.get('anchor_day'), row.get('max_age'))
            else:
                invalid = valid = None
            yield Fact(e['id'], 'rapid_drop', stage, side, e['title'], 'ended' if ends or stage in ('invalidated', 'expired') else status,
                       e['occurred_on'], price, invalid, valid, raw_ids=original[:1], related=related,
                       ends=ends, retired=ends, evidence=evidence,
                       retest_on=e['occurred_on'] if kind in ('auto_retest_long', 'manual_retest_long', 'retest_watch') else None)
    for anchor in anchors.values():
        if anchor['id'] in represented:
            continue
        floor = anchor.get('bottom')
        if anchor.get('source') == 'manual' and anchor.get('initial_low') is not None:
            floor = max(anchor['initial_low'], floor) if floor is not None else anchor['initial_low']
        yield Fact(anchor['id'], 'rapid_drop', 'watch', 'neutral', '급락 기준대 재시험 관찰',
                   'new' if day == anchor['day'] else 'maintained', anchor['day'], anchor.get('reference_price'),
                   _boundary(floor, '미만'), _until(anchor['day'], row.get('max_age')),
                   evidence=_fact_values(anchor, [('initial_low', '기준 봉 저가'), ('bounced_on', '반등 확인일'),
                                                  ('bottom', '기준 하단'), ('top', '기준 상단')]))
