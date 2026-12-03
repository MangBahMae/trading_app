"""상승 대응 및 급락 v0.3의 선택일 원본에서 이어지는 전이와 종료 조건."""
from datetime import date, timedelta

from app.services.guidance_rules import condition, guide, transition
from app.services.rapid_drop_signals import CANDIDATE_TYPES


def _level(field, op, price, name, *, dynamic=False):
    names = {'open': '당일 시가', 'high': '당일 고가', 'low': '당일 저가',
             'close': '당일 종가', 'previous_close': '직전 종가'}
    return condition(names[field], field=field, op=op, value=price, reference=name, dynamic=dynamic)


def _zone_end(versions, key):
    # through는 조회 마지막 날 또는 이후에 관찰한 교체일일 수 있다. 최초 좌표의 종료일만 사용한다.
    return next((v.get('end') for v in versions if v['key'] == key and v['kind'] == 'zone'), None)


def _missing():
    return guide('선택일의 원본 기준을 확인할 수 없습니다.', availability='insufficient')


def _rise_support(kind, event, level, day, versions, selected_close):
    lo, hi = level['bottom'], level['top']
    through = _zone_end(versions, event['version'])
    end_stage = 'invalidated' if kind == 'support_retest_short' else 'released'
    if through and day >= through:
        return guide('이 존은 오늘 마감까지 유효합니다. 다음 봉부터 이 버전의 지지를 적용하지 않습니다.',
                     exits=[transition(end_stage, condition('수동 존의 적용 기간이 끝납니다.'), through=through)])
    exits = [transition(end_stage, _level('close', 'gte', hi, '지지 상단'), through=through,
                        sequence='같은 지지 기준이 유효한 봉에서 회복하면 이번 이탈 추적을 종료합니다.')]
    if event.get('source') == 'manual':
        exits.append(transition(end_stage, condition('같은 수동 도형 버전이 교체되거나 종료됩니다.'), through=through))
    if kind == 'support_retest_short':
        return guide('발행된 숏 후보는 같은 지지의 회복을 추적합니다.', exits=exits)
    next_steps = []
    if kind == 'support_break':
        next_steps.append(transition('retest_touch',
            _level('previous_close', 'lt', lo, '지지 하단'), _level('open', 'lte', lo, '지지 하단'),
            _level('high', 'gte', lo, '지지 하단'), through=through,
            sequence='이탈일 이후 같은 지지 기준이 유효한 별도 봉에서 접촉을 확인합니다.'))
    next_steps.append(transition('short_candidate', _level('close', 'lt', lo, '지지 하단'),
        _level('close', 'lt', selected_close, '판정일 직전 마감 종가', dynamic=True), through=through,
        sequence=('같은 지지의 접촉봉 또는 이후 봉에서 두 조건을 함께 확인합니다.' if kind == 'support_break'
                  else '접촉을 이미 확인했습니다. 같은 지지의 상단 회복 전 후속 봉에서 두 조건을 함께 확인합니다.')))
    summary = ('롱 보유 시 지지 이탈에 따른 종료 검토입니다. 별도 봉의 아래쪽 재시험과 재하락을 확인합니다.'
               if kind == 'support_break' else '아래쪽 재시험을 확인했습니다. 같은 지지에서 종가 재하락을 확인합니다.')
    return guide(summary, next_steps=next_steps, exits=exits)


def rising(fact, row, day, *, origins, versions, **state):
    if fact.status == 'ended':
        return guide('원본 관찰 또는 후보의 추적이 종료됐습니다.', availability='ended')
    events = row.get('events', ())
    event = next((e for e in events if e['id'] == fact.id), None) or origins.get(fact.id)
    if not event:
        return _missing()
    kind = event['kind']
    if kind == 'high_retry_failed':
        return guide('고점 재시도 실패는 숏 관찰로 유지됩니다. 이 관찰 자체의 후보 승급 규칙은 없습니다.',
                     exits=[transition('released', _level('close', 'gt', event['watch_breakout'], '관찰 해제 가격'))],
                     availability='no_followup')
    detail = row.get('details', {}).get('drawings', {})
    levels = [l for l in detail.get('levels', ()) if l['version'] == event.get('version')]
    same_day = [e for e in events if e.get('version') == event.get('version')]
    if kind in ('support_break', 'support_retest_touch', 'support_retest_short'):
        if kind == 'support_retest_touch' and any(e['kind'] in ('support_reclaimed', 'support_retest_short') for e in same_day):
            return guide('재시험 접촉봉에서 후속 회복 또는 숏 후보 판정까지 발생했습니다.', availability='no_followup')
        level = next((l for l in levels if l['kind'] != 'resistance'), None)
        selected_close = getattr(state.get('bar'), 'close', None)
        return _rise_support(kind, event, level, day, versions, selected_close) if level else _missing()
    if kind in ('resistance_touch', 'resistance_rejected'):
        if kind == 'resistance_touch' and any(e['kind'] == 'resistance_broken' for e in same_day):
            return guide('접촉 당일 종가가 상단을 돌파해 해당 접촉 추적이 끝났습니다.', availability='ended')
        level = next((l for l in levels if l['kind'] == 'resistance'), None)
        if not level:
            return _missing()
        ema = level['source'] in ('EMA50', 'EMA200')
        name = '판정일 ' + level['source'] if ema else '수동 저항 상단'
        upper = level['current_price'] if ema else level['top']
        through = _zone_end(versions, event['version'])
        exits = [transition('released', _level('close', 'gt', upper, name, dynamic=ema),
                            sequence=('접촉 또는 거부 관찰을 해제합니다.' if ema else
                                      '같은 수동 저항 버전이 유효한 봉에서 상단을 돌파하면 해제합니다.'),
                            through=through)]
        if not ema:
            rejected = kind == 'resistance_rejected'
            version_end = transition('invalidated' if rejected else 'released',
                                     condition('수동 저항 버전의 교체·종료로 기존 거부 관찰이 무효가 됩니다.' if rejected
                                               else '수동 저항 버전의 교체·종료로 거부 확인 전의 접촉 추적이 끝납니다.'),
                                     through=through)
            if through and day >= through:
                return guide('이 존의 마지막 유효 봉입니다. 다음 봉에는 이 버전의 저항을 적용하지 않습니다.',
                             exits=[version_end])
            exits.append(version_end)
        if kind == 'resistance_rejected':
            return guide('저항 거부는 숏 관찰로 유지됩니다. 같은 관찰에서 숏 후보를 발행하지 않습니다.',
                         exits=exits, availability='no_followup')
        checks = [_level('close', 'lt', level['touch_low'], '접촉봉 저가'),
                  _level('close', 'lt', level['bottom'], '접촉 당시 하단')]
        if ema:
            checks.append(_level('close', 'lt', level['current_price'], name, dynamic=True))
        return guide('접촉일 이후 봉이 저항 아래에서 거부를 확인하면 숏 관찰을 발행합니다.',
                     next_steps=[transition('watch', *checks, through=through,
                                            sequence='접촉봉 이후 같은 기준이 유효한 별도 마감봉에서 모두 확인합니다.')], exits=exits)
    if kind == 'trendline_wick_recovery':
        level = next((l for l in levels if l['kind'] == 'trend'), None)
        if not level:
            return _missing()
        return guide('우상향 추세선에서 꼬리가 회복됐습니다. 같은 버전에서 종가 이탈이 생기면 기존 롱 종료 검토입니다.',
                     next_steps=[transition('long_exit',
                         _level('previous_close', 'gte', level['price'], '직전 봉의 투영선', dynamic=True),
                         _level('close', 'lt', level['price'], '판정일의 투영선', dynamic=True),
                         sequence='선택일 표시값은 현재 선 가격입니다. 각 봉의 날짜에 맞게 다시 투영합니다.')])
    if kind == 'trendline_exit_long':
        return guide('롱 보유 시 우상향 추세선 이탈로 종료를 검토하는 당일 사건입니다. 후속 숏 후보 규칙은 없습니다.',
                     availability='no_followup')
    return guide('당일 사건으로 기록합니다. 이 원본이 직접 발행하는 후속 후보는 없습니다.', availability='no_followup')


def _anchor_endings(anchor, through, candidate):
    lo = anchor['bottom']
    end_stage = 'invalidated' if candidate else 'released'
    manual = anchor['source'] == 'manual'
    exits = []
    if manual:
        exits.append(transition(end_stage, condition('같은 수동 지지의 좌표 버전이 교체됩니다.'), through=through))
        exits.append(transition('expired', condition('대체 버전 없이 기존 수동 지지 버전이 종료됩니다.'), through=through))
    exits.append(transition('expired', condition(f'{through} 마감까지 유효하며 그 다음 봉부터 기한이 만료됩니다.'),
                            through=through, sequence='수동 버전의 교체·종료를 먼저 확인합니다.' if manual else None))
    sequence = '같은 수동 버전과 기한이 유효한 봉에서 종가를 확인합니다.' if manual else '기한 안의 봉에서 종가를 확인합니다.'
    exits.append(transition(end_stage, _level('close', 'lt', lo, '기준대 하단'), through=through, sequence=sequence))
    if manual:
        exits.append(transition(end_stage, _level('close', 'lt', anchor['initial_low'], '최초 기준봉 저가'),
                                through=through, sequence=sequence))
    if candidate:
        exits.append(transition('invalidated', _level('close', 'lt', candidate['reaction_low'], '후보 반응봉 저가'),
                                through=through, sequence='기준대가 유효하게 남은 경우에 후보의 반응봉 저가를 확인합니다.'))
    return exits


def _retest_steps(anchor, cfg, through, day):
    lo, hi = anchor['bottom'], anchor['top']
    steps = []
    remaining = (date.fromisoformat(through) - date.fromisoformat(day)).days
    if remaining <= 0:
        return steps
    bounced = anchor['bounced_on']
    if not bounced:
        bounce = anchor['reference_price'] * (1 + cfg.rebound)
        steps.append(transition('watch', _level('close', 'gte', bounce, f'기준봉 종가에서 {cfg.rebound:.2%} 반등'),
                                _level('close', 'gt', hi, '기준대 상단'), through=through,
                                sequence='기준일 이후 같은 기준이 유효한 별도 봉에서 반등을 먼저 확인합니다.'))
        if remaining < 2:
            return steps
    checks = [_level('low', 'lte', hi, '기준대 상단'), _level('high', 'gte', lo, '기준대 하단'),
              _level('close', 'gte', lo, '기준대 하단')]
    if anchor['source'] == 'auto':
        checks.append(_level('close', 'lte', hi, '자동 기준대 상단'))
    checks.extend([condition('저가가 최초 기준봉 저가를 밑돌면 종가가 그 저가 이상으로 회복해야 합니다.',
                             field='close', op='gte', value=anchor['initial_low'], reference='최초 기준봉 저가'),
                   condition('도지·망치형·역망치형 중 하나가 확인됩니다.'),
                   condition('같은 기준의 재시험 후보는 최초 한 번만 발행합니다.')])
    steps.append(transition('long_candidate', *checks, through=through,
                 sequence=(f'{bounced} 반등 확인 이후 같은 기준이 유효한 별도 봉에서 재시험합니다.' if bounced
                           else '앞의 반등 확인봉 이후 같은 기준이 유효한 별도 봉에서 재시험합니다.')))
    return steps


def falling(fact, row, day, *, cfg, versions=(), issued_drop_retests=(), **state):
    if fact.status == 'ended':
        return guide('원본 후보가 무효화·교체되거나 만료되어 추적이 끝났습니다.', availability='ended')
    signals = [*row.get('signals', ()), *row.get('maintained_candidates', ())]
    signal = next((s for s in signals if s['id'] == fact.id), {})
    kind = signal.get('type')
    anchors = row.get('active_anchors', ())
    anchor = next((a for a in anchors if a['id'] == (signal.get('anchor_id') or fact.id)), None)
    if kind in ('support_recovery_trap', 'recovery_observed', 'brake_watch'):
        return guide('당일 모양 또는 회복 관찰입니다. 동일 사건을 후보로 승급하는 규칙은 없습니다.',
                     availability='no_followup')
    if kind == 'acceleration_warning':
        return guide('하락 속도의 추가 가속을 표시합니다. 이 속도 경보에서 직접 발행하는 후보는 없습니다.',
                     availability='no_followup')
    if kind == 'wick_recovery':
        return guide('기존 후보 반응봉 저가를 꼬리로 하회한 뒤 종가로 회복했습니다. 당일 관찰만 기록합니다.',
                     availability='no_followup')
    if kind in ('retest_watch', 'strong_recovery_observed'):
        if not anchor:
            return guide('접촉 당일 기준이 종료되어 같은 기준의 재시험 후보 추적이 끝났습니다.', availability='ended')
        return guide('기준대 접촉 또는 상단 위 회복을 기록한 당일 관찰입니다. 이 사건에서 후속 후보를 발행하지 않습니다.',
                     availability='no_followup')
    if not anchor:
        return _missing()
    through = (date.fromisoformat(anchor['day']) + timedelta(days=cfg.max_age)).isoformat()
    zone_end = _zone_end(versions, anchor.get('support_version_id'))
    if zone_end:
        through = min(through, zone_end)
    candidate = signal if kind in CANDIDATE_TYPES else None
    if day >= through:
        if anchor['source'] == 'manual':
            return guide('오늘이 수동 기준의 마지막 유효 봉입니다. 다음 봉에서는 버전 교체를 기한 만료보다 먼저 확인합니다.',
                         exits=[transition('invalidated' if candidate else 'released',
                                          condition('같은 수동 지지의 새 좌표 버전이 기존 버전을 대체합니다.'), through=through),
                                transition('expired', condition('같은 지지의 교체 버전 없이 유효기간이 끝납니다.'),
                                           through=through)])
        return guide('오늘이 이 기준의 마지막 유효 봉입니다. 이후 마감봉에서 같은 기준의 후보를 발행하지 않습니다.',
                     exits=[transition('expired', condition('다음 마감봉에 이 기준의 유효기간이 끝납니다.'), through=through)])
    exits = _anchor_endings(anchor, through, candidate)
    if candidate:
        if kind == 'manual_first_long':
            summary = ('수동 지지 첫 반응으로 발행된 롱 후보입니다. 최초 반응봉의 저가와 같은 지지 버전을 추적합니다.')
        else:
            summary = '반등 후 재시험으로 발행된 롱 후보입니다. 같은 후보의 반응봉 저가와 기준대 하단을 추적합니다.'
        return guide(summary, exits=exits)
    already = anchor['id'] in issued_drop_retests or any(s['anchor_id'] == anchor['id'] and
              s['type'] in ('manual_retest_long', 'auto_retest_long') for s in signals)
    if already:
        return guide('같은 기준에서 재시험 후보를 이미 발행했습니다. 기존 기준의 수명만 추적합니다.', exits=exits)
    summary = '기준대에서 반등과 후속 재시험을 추적합니다. 재시험은 반등 확인일 이후 봉에서 판정합니다.'
    return guide(summary, next_steps=_retest_steps(anchor, cfg, through, day), exits=exits)
