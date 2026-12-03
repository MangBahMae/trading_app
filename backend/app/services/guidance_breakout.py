"""선택한 봉에서 살아 있는 도형 버전의 돌파 시도만 설명한다."""
from app.services import breakout_retest, unified_sources
from app.services.guidance_rules import condition, guide, transition


def describe(fact, row, day, bar, versions):
    current = {event['id']: event for event in row['active']}
    event = current.get(fact.id)
    if event is None:
        if fact.stage == 'long_exit':
            return guide('롱 보유 시 참고 · 별도의 돌파 시도에서 재시험을 추적합니다.', availability='no_followup')
        return guide('당일 발생 사건입니다. 이후 단계는 현재 활성 도형 시도에서 확인합니다.', availability='no_followup')

    kind = event['type']
    low, high = event['current_bottom'], event['current_top']
    moving = event['drawing_kind'] == 'trend'
    # through에는 훗날 확인한 편집일도 들어온다. 등록 당시의 존 좌표 종료일만 미리 알 수 있다.
    zone_end = next((v.get('end') for v in versions if v['key'] == event['version_id'] and v['kind'] == 'zone'), None)
    def boundary(label, field, op, upper):
        return condition(label, field=field, op=op, value=high if upper else low,
                         reference='당일 도형 ' + ('상단' if upper else '하단'), dynamic=moving)

    candidate = next((e for e in current.values() if e['attempt_id'] == event['attempt_id']
                      and e['version_id'] == event['version_id'] and e['type'] in ('short_candidate', 'long_candidate')), None)
    limit = (unified_sources._until(candidate['confirmed_date'], breakout_retest.CANDIDATE_DISPLAY_BARS)
             if candidate else fact.valid_through)
    through = min(zone_end, limit) if zone_end and limit else zone_end or limit
    exits = [transition('invalidated', condition('사용 중인 수동 도형의 좌표 버전이 교체됩니다.'), through=through),
             transition('invalidated' if candidate else 'expired',
                        condition('사용 중인 도형 버전이 종료됩니다.'), through=through)]
    if zone_end and day >= zone_end:
        return guide('오늘이 이 존의 마지막 유효일입니다. 다음 봉에는 버전 종료 또는 교체를 먼저 적용합니다.',
                     exits=exits)
    if limit and (not zone_end or limit < zone_end):
        exits.append(transition('expired', condition('같은 버전이 계속되면 마지막 허용 봉 다음에 만료됩니다.'),
                                through=limit))
    if limit and day >= limit:
        return guide('오늘이 마지막 허용 마감봉입니다. 다음 봉부터 기존 시도의 표시가 끝납니다.', exits=exits)
    # 후보와 존 내부 주의가 동시에 남을 수 있다. 별도 관찰 카드에서도 새 후보 발행을 예고하지 않는다.
    if candidate:
        long = candidate['type'] == 'long_candidate'
        stop = boundary('종가가 하단을 이탈' if long else '종가가 상단을 회복', 'close', 'lt' if long else 'gte', not long)
        exits.append(transition('invalidated', stop, sequence='현재 버전과 기한이 유효한 봉', through=through))
        if kind == 'breakout_caution':
            recovery = transition('watch', boundary('종가가 상단을 회복', 'close', 'gte', True),
                                  sequence='돌파 유지 주의를 해제하고 상단 회복을 기록합니다. 기존 롱 후보는 유지합니다.',
                                  through=through)
            return guide('기존 롱 후보를 추적하는 중입니다. 존 내부 복귀 주의는 상단 이상 마감하면 해제됩니다.',
                         next_steps=[recovery], exits=exits)
        return guide('기존 후보의 도형 경계와 남은 표시 기한을 확인합니다.', exits=exits)

    above = kind in ('breakout_up', 'breakdown_failed', 'returned_above', 'breakout_caution')
    stop = boundary('상향 시도 실패' if above else '하향 이탈 실패 · 상향 회복 시도로 전환',
                    'close', 'lt' if above else 'gte', not above)
    exits.append(transition('watch', stop, sequence='현재 버전과 기한이 유효한 봉', through=through))
    if above:
        retest = transition('long_candidate', boundary('저가가 상단에 닿음', 'low', 'lte', True),
                            boundary('고가가 하단에 닿음', 'high', 'gte', False),
                            boundary('종가가 상단을 지킴', 'close', 'gte', True),
                            sequence='돌파 또는 회복 이후 별도 봉에서 세 조건을 함께 확인', through=through)
        steps = [retest]
        if low < high:
            if kind == 'breakout_caution':
                steps.append(transition('watch', boundary('저가가 상단 위에 머묾', 'low', 'gt', True),
                                        boundary('종가가 상단 이상', 'close', 'gte', True),
                                        sequence='존 내부 주의 후 접촉 없이 상단을 회복하면 상단 회복 관찰입니다.',
                                        through=through))
            else:
                steps.append(transition('watch', boundary('종가가 하단 이상', 'close', 'gte', False),
                                        boundary('종가가 상단 미만', 'close', 'lt', True),
                                        sequence='존 안으로 처음 복귀하면 돌파 유지 주의를 표시합니다.', through=through))
        return guide('별도 봉의 도형 재시험과 종가 위치를 확인합니다.', next_steps=steps, exits=exits)

    # 수평선·존은 상승 대응에서 동일 이탈/접촉 ID로 발행한 사건을 재사용한다.
    match = [] if moving else [condition('상승 대응 원본이 같은 버전·이탈 시도의 사건을 발행')]
    touch = [condition('직전 종가가 직전 하단 아래', field='previous_close', op='lt', value=low,
                       reference='판정 봉 직전의 도형 하단', dynamic=moving),
             boundary('시가가 당일 하단 이하', 'open', 'lte', False),
             boundary('고가가 당일 하단 이상', 'high', 'gte', False)]
    reject = [boundary('종가가 당일 하단 아래', 'close', 'lt', False),
              condition('종가가 직전 종가보다 낮음', field='close', op='lt', value=bar.close,
                        reference='판정 봉의 직전 종가', dynamic=True)]
    if kind == 'retest_below':
        return guide('아래쪽 접촉이 확인됐습니다. 하단 아래에서 전일보다 낮게 마감하는지 확인합니다.',
                     next_steps=[transition('short_candidate', *reject, *match,
                                            sequence='이미 확인된 접촉 이후 · 상단 회복 시 이 경로 종료', through=through)],
                     exits=exits)
    return guide('이탈 이후 별도 봉의 아래쪽 접촉과 그 뒤 재하락 마감을 확인합니다.',
                 next_steps=[transition('retest_touch', *touch, *match, sequence='이탈 이후 별도 봉 · 상단 이상 마감하면 회복으로 전환', through=through),
                             transition('short_candidate', *reject, *match,
                                        sequence='이탈 후 아래쪽 접촉이 선행 · 접촉 봉 자체 또는 후속 봉에서 재하락',
                                        through=through)], exits=exits)
