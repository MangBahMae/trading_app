"""통합 판정에 이미 선택된 사건과 연결된 원본만 설명한다."""
import logging

from app.services import guidance_breakout, guidance_response, guidance_structures
from app.services.guidance_rules import guide
from app.services.unified_decisions import CANDIDATES

logger = logging.getLogger(__name__)


def _conflict(decision, signals):
    if decision['stage'] != 'conflict':
        return None
    candidates = {s['direction'] for s in signals if s['id'] in decision['event_ids']
                  and s['status'] != 'ended' and s['stage'] in ('long_candidate', 'short_candidate')}
    if len(candidates) == 2:
        return dict(kind='candidate_candidate', label='롱 후보와 숏 후보가 동시에 유효')
    if candidates:
        side, = candidates
        label = '롱 후보와 숏 관찰·구조 근거' if side == 'long' else '숏 후보와 롱 관찰·구조 근거'
        return dict(kind='candidate_evidence', label=label + '가 동시에 유효')
    return dict(kind='evidence_evidence', label='양쪽 관찰·구조 근거가 동시에 유효')


def _source(fact, day, *, rise, origins, breakout, drop, structures, **state):
    if fact.status == 'ended' or fact.stage in ('expired', 'invalidated'):
        return guide('이 원본 사건의 추적이 종료됐습니다.', availability='ended')
    if fact.source == 'daily_bullish_engulfing':
        return guide('선택일에 지지 반응을 확인했습니다. 이 캔들 관찰에는 독립적인 후보 전환·유지 규칙이 없습니다.',
                     availability='no_followup')
    if fact.source == 'breakout':
        return guidance_breakout.describe(fact, breakout, day, state['bar'], state['versions'])
    if fact.source == 'rapid_drop':
        return guidance_response.falling(fact, drop, day, **state)
    if fact.source == 'rise':
        return guidance_response.rising(fact, rise, day, origins=origins, **state)
    return guidance_structures.describe(fact, structures[fact.source], day, **state)


def _reason(fact):
    # 선행 돌파일 또는 첫 고점만으로 후속 재시험 후보가 성립한 것처럼 표시하지 않는다.
    detail = (f'재시험일 {fact.retest_on}' if fact.stage in CANDIDATES and fact.retest_on
              else next(iter(fact.evidence), None))
    return f'{fact.label} · {detail}' if detail and detail != fact.label else fact.label


def build(day, decision, signals, groups, **inputs):
    events = []
    if decision['stage'] != 'unknown':
        for event_id, members in groups:
            for fact in members:
                try:
                    spec = _source(fact, day, **inputs)
                except (KeyError, TypeError, ValueError, IndexError, ArithmeticError):
                    # 원본 선택 필드가 빠진 경우에도 이미 계산된 대표 판단·다른 원본의 안내는 보존한다.
                    logger.exception('원본 후속 조건을 구성하지 못했습니다 (%s, %s)', fact.source, day)
                    spec = guide('원본의 후속 조건 자료가 부족합니다.', availability='insufficient')
                events.append(dict(event_id=event_id, source_id=fact.id, source=fact.source, stage=fact.stage,
                                   direction=fact.direction, status=fact.status, occurred_on=fact.day,
                                   reference_price=fact.price, invalidation=fact.invalidation, reason=_reason(fact), **spec))
    return dict(date=day, conflict=_conflict(decision, signals), events=events)
