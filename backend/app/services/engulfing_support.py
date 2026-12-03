"""당일 원본 엔진이 확인한 지지 접촉과 마감 반응을 출처별로 보존한다."""
from collections import defaultdict

import pandas as pd

from app.services import breakout_retest, chart_structure, dashboard, triple_structure


def _reaction(day, bar, source, kind, key, lo, hi, *, version=None, anchor=None, structure=None,
              attempt=None, reference=None, ids=()):
    if not (0 < lo <= hi and bar.low <= hi and bar.high >= lo and bar.close >= lo):
        return None
    close = float(bar.close)
    response = ('above' if close > hi else 'at_upper' if close == hi else
                'at_lower' if close == lo else 'inside')
    return dict(id=f'engulfing-support:{day}:{key}', occurred_on=day, source=source, kind=kind,
                drawing_id=version['support_id'] if version else None, version_id=version['key'] if version else None,
                anchor_id=anchor, structure_id=structure, attempt_id=attempt, reference_price=float(lo if reference is None else reference),
                bottom=float(lo), top=float(hi), close=close, touched=True, close_response=response,
                source_event_ids=list(dict.fromkeys(i for i in ids if i)))


def _line_test(bar, previous, version):
    """선 엔진의 시가 방향·동률 규칙을 재사용한다. 근접만 한 봉은 호출 전에 제외한다."""
    line = dict(version, line_type=version['kind'], id=version['support_id'], created_at=version['known_from'])
    if version['kind'] == 'horizontal':
        line['price1'] = version['bottom']
    records = [bar] if previous is None else [previous, bar]
    frame = pd.DataFrame([{k: getattr(b, k) for k in ('open_time', 'open', 'high', 'low', 'close')}
                          for b in records])
    signals = dashboard.manual_lines.compute_manual_line_signals(frame, [line])
    return any(s.direction == 'long' for s in signals[len(records) - 1])


def _drawing_test(bar, previous, version, lo, hi):
    if not (0 < lo <= hi and bar.low <= hi and bar.high >= lo and bar.close >= lo):
        return False
    if version['kind'] != 'zone':
        return _line_test(bar, previous, version)
    prior = None if previous is None else previous.close
    # 상단 돌파만으로 지지 방어가 성립하지 않는다. 이탈 외 long은 원본의 지지 반응·스윕이다.
    if prior is not None and breakout_retest.crossed_above(prior, hi, bar.close, hi):
        return False
    classified = dashboard.zone_signals._classify_day(bar.open, bar.high, bar.low, bar.close,
                                                       prior, hi, lo, first_touch_only=True)
    return classified is not None and classified[1] == 'long'


def _structures(day, bar, structures):
    for s in structures:
        if not s or s['status'] != 'new' or s['occurred_on'] != day or s.get('publication') == 'pending':
            continue
        source = s.get('pattern') or ('double_bottom' if 'first_low' in s else 'double_top')
        if source not in ('double_bottom', 'triple_bottom', 'rounded_bottom'):
            continue
        if s['kind'] in ('neckline_retest', 'candidate'):
            price = s['neckline']['price']
            lo = hi = price
            kind = 'retest'
        elif (source, s['kind']) in (('double_bottom', 'low_retry'), ('triple_bottom', 'watch')):
            price = s['first_low']['price'] if source == 'double_bottom' else s['tests'][0]['price']
            tolerance = chart_structure.LOW_TOLERANCE if source == 'double_bottom' else triple_structure.LOW_TOLERANCE
            lo, hi = price * (1 - tolerance), price * (1 + tolerance)
            kind = 'low_retry'
        else:
            continue
        if bar.close >= price:
            yield _reaction(day, bar, source, kind, s['structure_id'], lo, hi, structure=s['structure_id'],
                            reference=price, ids=[s['id'], s.get('linked_event_id')])


def reactions(day, bar, *, observation, rise, breakout, structures, versions, previous_bar=None):
    """같은 버전의 일반 접촉은 당일의 구체적 원본 반응에 귀속한다. 다른 기준·시도는 분리한다."""
    versions = {v['key']: v for v in versions if v['known_from'] <= day <= v['through']
                and (v['kind'] != 'trend' or max(v['time1'], v['time2']) <= day)}
    direct = {}
    raw_ids = defaultdict(list)
    specific = []
    for key, v in versions.items():
        lo, hi = breakout_retest._bounds(v, bar)
        first = max(v['known_from'], v['time1'], v['time2']) if v['kind'] == 'trend' else v['known_from']
        prior = previous_bar if previous_bar is not None and previous_bar.open_time.date().isoformat() >= first else None
        if _drawing_test(bar, prior, v, lo, hi):
            direct[key] = 'support_reaction'
    for level in observation.support_evaluations:
        if level.status == 'reaction' and level.version_id in versions:
            direct[level.version_id] = 'support_reaction'
    for e in rise['events']:
        if e['kind'] == 'trendline_wick_recovery' and e['date'] == day:
            key = e['version']
            if key in versions:
                direct[key] = 'wick_recovery'
                raw_ids[key].append(e['id'])
    for e in breakout['events']:
        key = e['version_id']
        if e['confirmed_date'] != day or key not in versions:
            continue
        v = versions[key]
        lo, hi = e['bottom'], e['top']
        if e['type'] == 'long_candidate':
            specific.append(_reaction(day, bar, v['kind'], 'retest', e['id'], lo, hi, version=v,
                                      attempt=e['attempt_id'], reference=hi, ids=[e['id']]))
        elif e['type'] == 'wick_sweep' and dashboard.zone_signals.sweep_direction(
                bar.open, bar.high, bar.low, bar.close, hi, lo) == 'long':
            direct[key] = 'wick_recovery'
            raw_ids[key].append(e['id'])

    anchors = {a.id: a for a in observation.active_anchors}
    by_anchor = defaultdict(list)
    for e in observation.events:
        if e.kind == 'reversal_observed' and e.support_version_id in direct:
            raw_ids[e.support_version_id].append(e.id)
        if e.kind in ('retest_observed', 'strong_recovery_observed', 'auto_retest_long',
                      'manual_first_long', 'manual_retest_long') and e.anchor_id in anchors:
            by_anchor[e.anchor_id].append(e)
    for key, events in by_anchor.items():
        a = anchors[key]
        v = versions.get(a.support_version_id)
        if a.source == 'manual' and not v:
            continue
        ids = [i for e in events for i in (e.id, e.candidate_id) if i]
        first = any(e.kind == 'manual_first_long' for e in events)
        specific.append(_reaction(day, bar, v['kind'] if v else 'auto_band',
                                  'support_reaction' if first else 'retest', key, a.zone_bottom, a.zone_top,
                                  version=v, anchor=key, reference=a.reference_price, ids=ids))

    result = [r for r in specific if r]
    for key, kind in direct.items():
        linked = [r for r in result if r['version_id'] == key]
        if linked:
            # 가격만 같은 다른 시도에는 원본 ID를 복사하지 않는다.
            if len(linked) == 1:
                linked[0]['source_event_ids'] = list(dict.fromkeys([*linked[0]['source_event_ids'], *raw_ids[key]]))
            continue
        v = versions[key]
        lo, hi = breakout_retest._bounds(v, bar)
        r = _reaction(day, bar, v['kind'], kind, key, lo, hi, version=v, ids=raw_ids[key])
        if r:
            result.append(r)
    result.extend(r for r in _structures(day, bar, structures) if r)
    return sorted(result, key=lambda r: r['id'])
