"""선택일의 통합 사건과 그날 엔진이 반환한 좌표를 연결하는 읽기 전용 투영."""
from app.services import unified_decisions


def _point(point):
    return dict(date=point['date'], price=point['price'])


def _body(pattern, source, bars, indices):
    if pattern.startswith('rounded_'):
        # 엔진이 네 구간을 판정한 실제 마감 종가. 이후 봉이나 가상의 보간 가격을 섞지 않는다.
        start = indices[source['formation_start']]
        end = indices[source['detected_on']]
        return [dict(date=bar.open_time.date().isoformat(), price=float(bar.close)) for bar in bars[start:end + 1]]
    if pattern.startswith('triple_'):
        points = sorted([*source['tests'], *source['turns']], key=lambda p: p['date'])
    else:
        side = 'low' if pattern == 'double_bottom' else 'high'
        points = (source['first_' + side], source['neckline'], source['retry_' + side])
    return [_point(p) for p in points]


def build(decision, signals, structures, bars, indices, previous_bottom):
    """패널의 실제 원본 ID만 연결한다. 이전 단계나 같은 가격을 가진 별개 사건은 합치지 않는다."""
    if decision['stage'] == 'unknown':
        return []
    representative_ids = set(decision['event_ids'])
    overlays = []
    for signal in signals:
        if signal['stage'] not in ('watch', 'structure', *unified_decisions.CANDIDATES, 'invalidated', 'expired'):
            continue
        for pattern in unified_decisions.STRUCTURE_DISPLAY_ORDER:
            source = structures.get(pattern)
            if source and source['id'] in signal['source_ids'] and pattern in signal['sources']:
                break
        else:
            continue
        neckline = _point(source['neckline'])
        confirmation = source.get('breakout_on') or source.get('breakdown_on')
        touch = source.get('retest_on')
        if pattern == 'double_bottom':
            # 원본 더블바텀은 재시험을 별도 필드 없이 후보 발행일로 기록한다.
            if source['kind'] == 'neckline_retest':
                touch = source['occurred_on']
            elif (previous_bottom and previous_bottom['kind'] == 'neckline_retest'
                  and previous_bottom['id'] == source['previous_id']):
                touch = previous_bottom['occurred_on']
        stage = 'candidate' if signal['stage'] in unified_decisions.CANDIDATES else signal['stage']
        overlays.append(dict(
            event_id=signal['id'], source_event_id=source['id'], structure_id=source['structure_id'],
            pattern=pattern, direction=signal['direction'], stage=stage, occurred_on=source['occurred_on'],
            active=stage not in ('invalidated', 'expired'), representative=signal['id'] in representative_ids,
            body=_body(pattern, source, bars, indices), neckline=neckline,
            confirmed=dict(date=confirmation, price=float(bars[indices[confirmation]].close)) if confirmation else None,
            retest=dict(date=touch, price=neckline['price']) if touch else None))
    return sorted(overlays, key=lambda item: not item['representative'])
