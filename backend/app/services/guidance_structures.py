"""일봉 구조 원본이 선택일에 기억하는 경계·접촉·기한으로 다음 판정 조건을 설명한다."""
from app.services.guidance_rules import condition, guide, transition


def _watch_steps(fact, signal, bottom, boundary, price, through):
    if bottom:
        crossing = (condition('직전 종가가 경계 이하', field='previous_close', op='lte', value=price, reference=boundary),
                    condition('당일 종가가 경계를 상향 돌파', field='close', op='gt', value=price, reference=boundary))
    else:
        crossing = (condition('직전 종가가 경계 이상', field='previous_close', op='gte', value=price, reference=boundary),
                    condition('당일 종가가 경계를 하향 이탈', field='close', op='lt', value=price, reference=boundary))
    steps = [transition('structure', *crossing, through=through,
                        sequence='관찰 이후 별도 마감봉에서 두 조건을 모두 확인합니다.')]
    if fact.source == 'double_top' and signal['kind'] == 'high_retry':
        # 더블탑만 독립된 상승 대응 원본을 받아 관찰을 갱신한다.
        # 그 원본이 더 늦은 고점을 택할 수 있으므로 현재 재시도 저가를 실패선으로 쓰지 않는다.
        steps.append(transition('watch',
            condition('상승 대응에서 같은 첫 고점의 재시도 실패가 확인됩니다.'),
            condition('그 원본의 재시도일이 구조의 재시도일과 같거나 이후입니다.'),
            condition('그 원본의 재시도 고가가 구조의 재시도 고가 이상이고 관찰 해제선 이하입니다.'),
            through=through,
            sequence='종가가 해제선을 넘거나 넥라인을 이탈하면 해당 판정이 먼저입니다. '
                     '그 외에는 위 조건을 모두 충족할 때 관찰 근거만 갱신하고 기존 기한을 유지합니다.'))
    return steps


def _short_retest(signal, boundary, price, through, selected_close):
    touch = signal.get('retest_on')
    steps = []
    if touch is None:
        steps.append(transition('retest_touch',
            condition('직전 봉이 경계 아래에서 마감', field='previous_close', op='lt', value=price, reference=boundary),
            condition('시가가 경계 이하', field='open', op='lte', value=price, reference=boundary),
            condition('고가가 경계에 닿거나 위로 움직임', field='high', op='gte', value=price, reference=boundary),
            condition('경계를 회복하지 않고 마감', field='close', op='lt', value=price, reference=boundary),
            sequence='이탈 확인 이후 별도 봉에서 네 조건을 모두 충족하면 접촉을 기록합니다.',
            through=through))
    sequence = (f'{touch}에 재시험 접촉을 확인했습니다. 이후 봉에서 두 조건을 모두 확인합니다.'
                if touch else '앞의 접촉이 먼저 필요합니다. 그 접촉봉 또는 이후 봉에서 두 조건을 모두 확인합니다.')
    steps.append(transition('short_candidate',
        condition('경계 아래에서 마감', field='close', op='lt', value=price, reference=boundary),
        condition('직전 종가보다 낮게 마감', field='close', op='lt', value=selected_close,
                  reference='판정 봉의 직전 마감 종가', dynamic=True),
        through=through, sequence=sequence))
    return steps


def describe(fact, signal, day, **state):
    if fact.stage == 'unknown' or not signal or signal.get('publication') == 'pending':
        return guide('원본 사건의 연결을 확인할 자료가 부족합니다.', availability='insufficient')
    if fact.status == 'ended' or fact.stage in ('expired', 'invalidated'):
        return guide('이 구조의 추적이 종료됐습니다.', availability='ended')
    if fact.stage == 'long_exit':
        return guide('롱 보유 시 참고 · 구조의 하향 이탈이 확인된 당일의 종료 주의입니다.',
                     availability='no_followup')

    bottom = fact.source in ('double_bottom', 'triple_bottom', 'rounded_bottom')
    rounded = fact.source in ('rounded_bottom', 'rounded_top')
    boundary = '형성 첫 봉의 ' + ('고가' if bottom else '저가') if rounded else '넥라인'
    price = (signal.get('neckline') or {}).get('price')
    invalid = signal.get('invalidation') or {}
    stop = invalid.get('price', signal.get('invalid_below'))
    op = invalid.get('comparison', 'lt' if bottom else None)
    through = signal.get('valid_through')
    selected = day.isoformat() if hasattr(day, 'isoformat') else day
    if not selected or not through or price is None or stop is None or op not in ('lt', 'gt', 'gte'):
        return guide('구조 원본의 가격 경계 또는 기한을 확인할 수 없습니다.', availability='insufficient')

    expiry = transition('expired', condition('마지막 허용 마감일 다음 봉부터 만료'),
                        sequence='기한이 지난 봉에서는 가격 조건보다 만료를 먼저 적용합니다.', through=through)
    if selected >= through:
        return guide('마지막 허용 마감봉까지 이 단계가 유지됐습니다. 다음 봉에서 만료됩니다.', exits=[expiry])

    if fact.stage == 'watch':
        if rounded:
            stop_name = '형성 구간의 최저가' if bottom else '형성 구간의 최고가'
        else:
            stop_name = '첫 저점' if bottom else '첫 고점의 허용 상단'
        summary = '관찰을 무효로 만드는 종가를 먼저 확인하고 경계 돌파 여부를 판단합니다.'
        steps = _watch_steps(fact, signal, bottom, boundary, price, through)
    elif fact.stage == 'structure':
        stop_name = boundary
        if bottom:
            summary = '상향 돌파가 확인됐습니다. 이후 별도 봉에서 같은 경계가 지지되는지 확인합니다.'
            steps = [transition('long_candidate',
                condition('당일 저가', field='low', op='lte', value=price, reference=boundary),
                condition('당일 고가', field='high', op='gte', value=price, reference=boundary),
                condition('당일 종가', field='close', op='gte', value=price, reference=boundary),
                through=through, sequence='돌파 확인봉 이후 별도 마감봉에서 세 조건을 모두 확인합니다.')]
        else:
            summary = ('경계에 접촉했습니다. 재하락 마감을 기다립니다.' if signal.get('retest_on')
                       else '하향 이탈이 확인됐습니다. 경계에 아래에서 접촉하고 다시 하락 마감하는지 확인합니다.')
            steps = _short_retest(signal, boundary, price, through, getattr(state.get('bar'), 'close', None))
    elif fact.stage in ('long_candidate', 'short_candidate'):
        stop_name = boundary
        summary = '발행된 후보를 기한 안에서 추적합니다.'
        steps = [transition('maintained',
            condition('당일 종가', field='close', op='gte' if bottom else 'lt', value=price, reference=boundary),
            sequence='후보 발행 이후 마감봉에서 기존 후보를 유지합니다.', through=through)]
    else:
        return guide('원본에 이 단계의 후속 조건이 정의되지 않았습니다.', availability='no_followup')

    failure = transition('invalidated', condition('당일 종가', field='close', op=op, value=stop, reference=stop_name),
                         through=through, sequence='기한 안에서는 이 종가 조건을 다음 단계보다 먼저 확인합니다.')
    return guide(summary, next_steps=steps, exits=[failure, expiry])
