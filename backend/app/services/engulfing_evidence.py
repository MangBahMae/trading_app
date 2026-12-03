"""선택일에 확인된 지지 반응만 기존 통합 사건에 연결한다."""
from dataclasses import replace

from app.services import unified_decisions as decisions
from app.services.unified_sources import Fact

SOURCE = 'daily_bullish_engulfing'
WATCH = '롱 관찰 · 지지 반응 동반 상승 장악형'


def _targets(reaction, signals, day):
    ids = set(reaction['source_event_ids'])
    matched = [s for s in signals if s['status'] != 'ended' and ids.intersection(s['source_ids'])]
    candidates = [s for s in matched if s['stage'] == 'long_candidate'
                  and (s['occurred_on'] == day or s['retest_on'] == day)]
    return candidates or [s for s in matched if s['stage'] in ('watch', 'structure')
                          and s['direction'] in ('neutral', 'long')]


def attach(result, shape, reactions, manual_history, candidate_evidence):
    """원본 후보의 ID로만 과거 추가 근거를 보존한다. 다음 날의 신규 관찰은 만들지 않는다."""
    original = result['signals']
    signals = []
    observations = []
    attached = {}
    promoted = set()
    candidate_linked = False
    for reaction in reactions:
        targets = _targets(reaction, original, shape['occurred_on'])
        if not targets:
            fact = Fact(reaction['id'], SOURCE, 'watch', 'long', WATCH, 'new',
                        shape['occurred_on'], price=reaction['reference_price'], related=reaction['source_event_ids'],
                        single_bar=True)
            observations.append(fact)
            targets = [decisions._merge(fact.id, [fact])]
            signals.extend(targets)
        reaction['linked_event_ids'] = [s['id'] for s in targets]
        # 한 번의 접촉을 여러 엔진이 관찰할 수 있다. 이미 방향이 있으면 그대로 쓰고,
        # 모두 중립일 때만 통합의 기존 정렬 순서에서 한 원본에 롱 관찰을 부여한다.
        if all(s['direction'] == 'neutral' for s in targets):
            promoted.add(targets[0]['id'])
        for signal in targets:
            attached.setdefault(signal['id'], []).append(reaction)
            candidate_linked |= signal['stage'] == 'long_candidate'

    signals.extend(original)
    next_evidence = {}
    for index, signal in enumerate(signals):
        identity = signal['id']
        is_candidate = signal['stage'] == 'long_candidate' and signal['status'] != 'ended'
        records = {}
        if is_candidate:
            for alias in signal['source_ids']:
                records.update(candidate_evidence.get(alias, {}))
        if identity in attached:
            records[shape['occurred_on']] = dict(shape=shape, reactions=attached[identity])
        if not records:
            continue
        updated = dict(signal, bullish_engulfing=list(records.values()))
        if identity in promoted:
            updated.update(direction='long', label=WATCH)
        signals[index] = updated
        if is_candidate:
            for alias in signal['source_ids']:
                next_evidence[alias] = records
    candidate_evidence.clear()
    candidate_evidence.update(next_evidence)

    if attached or any('bullish_engulfing' in s for s in signals):
        result['signals'] = signals
    if promoted or observations:
        signals.sort(key=decisions._order)
        if result['decision']['stage'] != 'unknown':
            result['decision'] = decisions._represent(signals, complete=True)
        if 'guidance_sources' in result:
            result['guidance_sources'] = [(key, [replace(f, direction='long') for f in facts] if key in promoted else facts)
                                          for key, facts in result['guidance_sources']]
            result['guidance_sources'].extend((f.id, [f]) for f in observations)
        if 'single_bar_ids' in result:
            result['single_bar_ids'].extend(f.id for f in observations)
    classification = None
    if shape['status'] == 'detected':
        classification = 'candidate_evidence' if candidate_linked else 'support_watch' if reactions else 'shape_only'
    return dict(shape=shape, classification=classification, manual_history=manual_history, reactions=reactions)
