"""각 마감일의 원본 사건을 ID로 합치고, 활성 단계와 방향에서 일봉 대표 판정을 정한다."""
from collections import defaultdict
from datetime import date

from app.services import unified_sources as sources


CANDIDATES = ('long_candidate', 'short_candidate')
DIRECTIONAL = ('watch', 'structure', *CANDIDATES)
SOURCE_ORDER = ('breakout', 'rise', 'rapid_drop', 'double_bottom', 'double_top', 'triple_bottom', 'triple_top',
                'rounded_bottom', 'rounded_top', 'daily_bullish_engulfing')
SOURCE_NAMES = dict(zip(SOURCE_ORDER, ('돌파·재시험', '상승 대응', '급락 대응', '더블바텀', '더블탑', '트리플바텀', '트리플탑',
                                       '둥근 바닥', '둥근 천장', '일봉 상승 장악형'), strict=True))
STRUCTURE_DISPLAY_ORDER = ('triple_bottom', 'triple_top', 'double_bottom', 'double_top', 'rounded_bottom', 'rounded_top')
PRIORITY = {'long_candidate': 0, 'short_candidate': 0, 'structure': 1, 'long_exit': 2,
            'watch': 3, 'invalidated': 4, 'expired': 5, 'unknown': 6, 'none': 7}


def _unique(values):
    return list(dict.fromkeys(v for v in values if v))


def _source_order(fact):
    return (SOURCE_ORDER.index(fact.source), fact.id)


def _groups(facts):
    """동일 판단의 명시적 linked_event_id만 따라간다. 직전 단계·같은 지지의 별도 시도는 독립이다."""
    roles = defaultdict(set)
    for f in facts:
        roles[f.id].add((f.stage, f.direction))
    links = {}
    for f in facts:
        role = (f.stage, f.direction)
        if f.link and f.link != f.id and (f.link not in roles or role in roles[f.link]):
            links[(f.id, role)] = f.link
    grouped = defaultdict(list)
    for f in facts:
        role = (f.stage, f.direction)
        canonical, seen = f.id, set()
        while (canonical, role) in links:
            seen.add(canonical)
            canonical = links[(canonical, role)]
            if canonical in seen:
                canonical = min(seen)
                break
        grouped[(canonical, role)].append(f)
    return grouped


def _merge(identity, members):
    members = sorted(members, key=_source_order)
    first = next((f for f in members if f.id == identity), members[0])
    aliases = _unique([identity, *(name for f in members for name in [f.id, *f.raw_ids])])
    related = _unique(name for f in members for name in [f.link, *f.related] if name not in aliases)
    stops = _unique(f.invalidation for f in members)
    if len(stops) > 1:
        stops = _unique(f'{SOURCE_NAMES[f.source]} · {f.invalidation}' for f in members if f.invalidation)
    linked_labels = [f'{SOURCE_NAMES[f.source]} 원본 · {f.label}' for f in members if f.label != first.label]
    evidence = _unique([*linked_labels, *(line for f in members for line in f.evidence)])
    dates = [f.valid_through for f in members if f.valid_through]
    retest_on = first.retest_on or next((f.retest_on for f in members if f.retest_on), None)
    signal = dict(id=identity, source_ids=aliases, related_ids=related, sources=_unique(f.source for f in members),
                  stage=first.stage, direction=first.direction, label=first.label,
                  status='new' if any(f.status == 'new' for f in members) else first.status,
                  occurred_on=first.day, reference_price=next((f.price for f in members if f.price is not None), None),
                  invalidation=' / '.join(stops) or None, valid_through=min(dates, default=None), evidence=evidence,
                  retest_on=retest_on)
    for member in members:
        if member.rounded:
            signal['rounded'] = member.rounded
            break
    return signal


def _order(s):
    # 동일 단계는 방향성이 있는 항목, 신규, 최근 발생, 원본 출처, ID 순으로 고정한다.
    priority = 6 if s['stage'] == 'watch' and s['direction'] == 'neutral' else PRIORITY[s['stage']]
    return (priority, s['direction'] == 'neutral', s['status'] != 'new',
            -date.fromisoformat(s['occurred_on']).toordinal(), SOURCE_ORDER.index(s['sources'][0]), s['id'])


def _headline(signal):
    # 같은 사건을 실제로 발행한 구조만 붙인다. 이전 더블/수동선의 관련 ID는 이름 선택에 쓰지 않는다.
    for source in STRUCTURE_DISPLAY_ORDER:
        if source in signal['sources']:
            name = SOURCE_NAMES[source]
            if name in signal['label']:
                return signal['label']
            if signal['stage'] == 'long_candidate':
                return f'롱 후보 · {name} 넥라인 지지 재시험'
            if signal['stage'] == 'short_candidate':
                return f'숏 후보 · {name} 넥라인 저항 재시험'
            if signal['stage'] == 'structure':
                move = '돌파' if signal['direction'] == 'long' else '이탈'
                return f'{name} 구조 확인 · 넥라인 종가 {move}'
            break
    return signal['label']


def _represent(signals, complete):
    pending = [s['id'] for s in signals if s['stage'] == 'unknown']
    if not complete or pending:
        return dict(stage='unknown', direction='neutral', label='미확인 · 통합 판정 보류', event_ids=pending)
    actionable = [s for s in signals if s['stage'] in DIRECTIONAL and s['status'] != 'ended'
                  and s['direction'] in ('long', 'short')]
    if {s['direction'] for s in actionable} == {'long', 'short'}:
        return dict(stage='conflict', direction='neutral', label='중립 · 롱·숏 근거 충돌',
                    event_ids=[s['id'] for s in actionable])
    visible = [s for s in signals if s['stage'] != 'none']
    if not visible:
        return dict(stage='none', direction='neutral', label='신호 없음', event_ids=[])
    best = visible[0]
    ids = [s['id'] for s in visible if s['stage'] == best['stage'] and s['direction'] == best['direction']]
    return dict(stage=best['stage'], direction=best['direction'], label=_headline(best), event_ids=ids)


def summarize(*, rise, breakout, bottom, top, triples, drop, complete=True, retired_candidate_ids=(), candidate_aliases=None,
              rise_origins=None, rounded=(), explain_lifetimes=False, collect_guidance_sources=False):
    """원본을 변경하지 않는다. 호출자가 이전 마감일까지의 후보 별칭·종료 ID를 누적해 넘길 수 있다."""
    day = (rise or {}).get('date')
    facts = [*sources.rising(rise, rise_origins), *sources.breakouts(breakout), *sources.falling(drop, day)]
    structures = [('double_bottom', bottom), ('double_top', top)]
    structures.extend((s['pattern'], s) for s in (triples or ()))
    structures.extend((s['pattern'], s) for s in rounded)
    for source, signal in structures:
        selected_day = day or (signal or {}).get('occurred_on')
        facts.extend(sources.structural(signal, source, selected_day))
    groups = _groups(facts)
    signals = [_merge(identity, members) for (identity, _), members in groups.items()]
    aliases = {alias: s['id'] for s in signals if s['stage'] in CANDIDATES for alias in s['source_ids']}
    prior = candidate_aliases or {}

    def candidate_id(identity):
        return prior.get(identity, aliases.get(identity, identity))

    ended = {v for f in facts for v in f.ends if v}
    retired = {candidate_id(v) for f in facts for v in f.retired if v}
    retired.update(candidate_id(v) for v in ended if v in prior or v in aliases)
    blocked = set(retired_candidate_ids) | retired
    visible = []
    for s in signals:
        if s['status'] != 'ended' and set(s['source_ids']).intersection(ended):
            continue
        if s['stage'] in CANDIDATES and any(candidate_id(v) in blocked or v in blocked for v in s['source_ids']):
            continue
        visible.append(s)
    visible.sort(key=_order)
    result = dict(decision=_represent(visible, complete), signals=visible,
                  candidate_aliases=aliases, retired_candidate_ids=sorted(retired))
    if collect_guidance_sources:
        result['guidance_sources'] = [
            (s['id'], sorted(groups[(s['id'], (s['stage'], s['direction']))], key=_source_order)) for s in visible
        ]
    if explain_lifetimes:
        result['single_bar_ids'] = [s['id'] for s in visible
                                    if all(f.single_bar for f in groups[(s['id'], (s['stage'], s['direction']))])]
    return result
