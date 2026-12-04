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


def _curve_region(pivot_date, window, field):
    return dict(pivot_date=pivot_date, samples=[
        dict(date=b.open_time.date().isoformat(), price=float(getattr(b, field))) for b in window])


def _annotation_curves(pattern, source, body, bars, indices):
    """화면 주석에만 쓸 실제 꼬리 구간. 가격 여백과 보간은 투영한 화면에서 적용한다."""
    top = pattern.endswith('_top')
    field = 'high' if top else 'low'
    if pattern.startswith('rounded_'):
        start, end = indices[source['formation_start']], indices[source['detected_on']]
        # 판정에 쓰인 평탄 구간 안에서 종가 극점일을 선택한다. 꼬리는 17봉 전부 보존한다.
        flat = source['phases'][2]
        middle = [p for p in body if flat['start_on'] <= p['date'] <= flat['end_on']]
        center = (max if top else min)(middle, key=lambda p: p['price'])
        return [_curve_region(center['date'], bars[start:end + 1], field)]

    tests = [indices[p['date']] for p in body[::2]]
    turns = [indices[p['date']] for p in body[1::2]]
    end = len(bars) - 1
    confirmed = source.get('breakout_on') or source.get('breakdown_on')
    if confirmed:
        end = min(end, indices[confirmed])
    if source['status'] == 'ended':
        end = min(end, indices[source['occurred_on']] - 1)

    def edge(i):
        # 바닥과 천장 모두 시험 가격대에서 멀어지는 방향이 양수가 되게 비교한다.
        return -bars[i].high if top else bars[i].low

    regions = []
    for n, pivot in enumerate(tests):
        left_gap = pivot - tests[n - 1] if n else tests[1] - pivot
        right_gap = tests[n + 1] - pivot if n + 1 < len(tests) else left_gap
        # 각 날개를 인접 시험 간격의 1/3(올림) 이내로 한정해 두 주석 사이를 비운다.
        left_bound = max(0, pivot - (left_gap + 2) // 3, turns[n - 1] if n else 0)
        right_bound = min(end, pivot + (right_gap + 2) // 3, turns[n] if n < len(turns) else end)

        left = right = pivot
        while left > left_bound and edge(left - 1) >= edge(left):
            left -= 1
        # 재시도 당일은 국지 극점으로 확정된 봉이 아니다. 바로 이어지는 추가 시험과
        # 그 뒤 실제 반응까지만 포함하며, 다시 가격대로 되돌아온 다른 시험은 포함하지 않는다.
        while right < right_bound and edge(right + 1) <= edge(right):
            right += 1
        while right < right_bound and edge(right + 1) >= edge(right):
            right += 1
        if right > left:
            regions.append(_curve_region(body[2*n]['date'], bars[left:right + 1], field))
    return regions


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
        body = _body(pattern, source, bars, indices)
        overlays.append(dict(
            event_id=signal['id'], source_event_id=source['id'], structure_id=source['structure_id'],
            pattern=pattern, direction=signal['direction'], stage=stage, occurred_on=source['occurred_on'],
            active=stage not in ('invalidated', 'expired'), representative=signal['id'] in representative_ids,
            body=body, neckline=neckline,
            annotation_curves=_annotation_curves(pattern, source, body, bars, indices),
            confirmed=dict(date=confirmation, price=float(bars[indices[confirmation]].close)) if confirmation else None,
            retest=dict(date=touch, price=neckline['price']) if touch else None))
    return sorted(overlays, key=lambda item: not item['representative'])
