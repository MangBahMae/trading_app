"""실제 구조 상태기가 넘긴 가격·선후관계·마지막 허용 봉을 안내와 대조한다."""
import operator

import pytest

from app.services import chart_structure, double_top, guidance_structures, rounded_structure, triple_structure
from app.services.unified_sources import structural
import rounded_examples
import test_chart_structure as bottom_example
import test_double_top as top_example
import triple_examples


def instruction(signal, source, day=None, fact_index=0):
    day = day or signal['occurred_on']
    fact = list(structural(signal, source, day))[fact_index]
    return guidance_structures.describe(fact, signal, day)


def comparisons(step):
    return [(c['field'], c['op'], c['value']) for c in step['conditions']]


@pytest.mark.parametrize('source', ['double_bottom', 'double_top', 'triple_bottom', 'triple_top',
                                    'rounded_bottom', 'rounded_top'])
def test_source_price_rules_and_candidate_lifecycle(source):
    if source == 'double_bottom':
        setup = bottom_example.SETUP + [bottom_example.BREAK, bottom_example.RETEST, bottom_example.LOSS]
        signals = [row['signal'] for row in chart_structure.build_timeline(bottom_example.bars(setup))]
    elif source == 'double_top':
        signals = [row['signal'] for row in double_top.build_timeline(bottom_example.bars(top_example.LIFECYCLE))]
    else:
        engine, example = ((rounded_structure, rounded_examples) if 'rounded' in source
                           else (triple_structure, triple_examples))
        rows = engine.build_timeline(example.frame_for(source))
        signals = [s for row in rows for s in row['signals'] if s['pattern'] == source]
    new = [s for s in signals if s and s['status'] == 'new']
    watch = new[0]
    confirmed = next(s for s in new if s['kind'] in ('double_bottom_confirmed', 'double_top_confirmed', 'confirmed'))
    candidate = next(s for s in new if s['kind'] in ('neckline_retest', 'neckline_retest_short', 'candidate'))
    ended = next(s for s in signals if s and s['status'] == 'ended')
    neck = watch['neckline']['price']
    bottom = source.endswith('bottom')
    w, c, issued = [instruction(s, source) for s in (watch, confirmed, candidate)]
    assert w['next_steps'][0]['stage'] == 'structure'
    assert comparisons(w['next_steps'][0]) == [
        ('previous_close', 'lte' if bottom else 'gte', neck), ('close', 'gt' if bottom else 'lt', neck)]
    stop = watch['invalid_below'] if source == 'double_bottom' else watch['invalidation']['price']
    assert comparisons(w['exits'][0]) == [('close', 'lt' if bottom else 'gt', stop)]
    assert [s['stage'] for s in w['next_steps'][1:]] == (['watch'] if source == 'double_top' else [])
    if bottom:
        assert comparisons(c['next_steps'][0]) == [('low', 'lte', neck), ('high', 'gte', neck), ('close', 'gte', neck)]
    else:
        assert [s['stage'] for s in c['next_steps']] == ['retest_touch', 'short_candidate']
        assert comparisons(c['next_steps'][0]) == [
            ('previous_close', 'lt', neck), ('open', 'lte', neck), ('high', 'gte', neck), ('close', 'lt', neck)]
        assert comparisons(c['next_steps'][1]) == [('close', 'lt', neck), ('close', 'lt', None)]
        assert c['next_steps'][1]['conditions'][1]['dynamic'] is True
        assert instruction(confirmed, source, fact_index=1)['availability'] == 'no_followup'
    assert issued['next_steps'][0]['stage'] == 'maintained'
    assert comparisons(issued['next_steps'][0]) == [('close', 'gte' if bottom else 'lt', neck)]
    assert comparisons(issued['exits'][0]) == [('close', 'lt' if bottom else 'gte', neck)]
    for raw, spec in zip((watch, confirmed, candidate), (w, c, issued)):
        assert all(s['through'] == raw['valid_through'] for s in spec['next_steps'] + spec['exits'])
        assert [s['stage'] for s in spec['exits']] == ['invalidated', 'expired']
    assert instruction(ended, source)['availability'] == 'ended'


def test_confirmed_contact_only_requires_rejection_and_previous_close_is_dynamic():
    frame = bottom_example.bars(top_example.LIFECYCLE)
    frame.loc[11, 'close'] = 98.8
    rows = double_top.build_timeline(frame)
    contact_day, rejected_day = rows[11], rows[12]
    signal = contact_day['signal']
    assert signal['retest_on'] == contact_day['date'] and signal['status'] == 'maintained'
    fact = next(structural(signal, 'double_top', contact_day['date']))
    selected_bar = frame.iloc[11]
    result = guidance_structures.describe(fact, signal, contact_day['date'], bar=selected_bar)
    step, = result['next_steps']
    assert step['stage'] == 'short_candidate' and contact_day['date'] in step['sequence']
    assert step['conditions'][1]['value'] == float(selected_bar.close) != signal['close']
    assert rejected_day['signal']['kind'] == 'neckline_retest_short'
    price, prior = signal['neckline']['price'], float(selected_bar.close)
    for close, expected in [(top_example.REJECT[-1], True), (price, False), (prior, False)]:
        assert all(operator.lt(close, prior if c['dynamic'] else c['value']) for c in step['conditions']) == expected


def test_expiry_overrides_price_on_bar_after_inclusive_limit():
    frame = bottom_example.bars(bottom_example.SETUP + [(102., 109., 101., 102.)] * 12 + [bottom_example.BREAK])
    rows = chart_structure.build_timeline(frame)
    penultimate, last, expired = rows[-3:]
    assert penultimate['signal']['valid_through'] == last['date']
    assert instruction(penultimate['signal'], 'double_bottom', penultimate['date'])['next_steps']
    limit = instruction(last['signal'], 'double_bottom', last['date'])
    assert limit['next_steps'] == [] and [s['stage'] for s in limit['exits']] == ['expired']
    assert expired['signal']['kind'] == 'expired'
    assert instruction(expired['signal'], 'double_bottom')['next_steps'] == []


def test_missing_link_or_price_never_generates_followup():
    watch = chart_structure.build_timeline(bottom_example.bars(bottom_example.SETUP))[-1]['signal']
    for signal in (dict(watch, publication='pending'), dict(watch, invalid_below=None), dict(watch, neckline=None)):
        result = instruction(signal, 'double_bottom')
        assert result['availability'] == 'insufficient'
        assert not result['next_steps'] and not result['exits']
