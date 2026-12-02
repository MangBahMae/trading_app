"""문서 경계의 독립 계산과 실제 가격 엔진이 합성 17봉 창에서 일치하는지 검사한다."""
from copy import deepcopy
from pathlib import Path
import sys

import pandas as pd
import pytest

from rounded_examples import CLOSES, TAIL, candles, frame_for
from test_chart_structure import bars

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.integration_audit import rounded as audit


def make_frame(pattern, *, trend=5., ratio=.4, spread=.5, turn=3., steps=(.2, .4, .7, 1.)):
    sign = 1 if pattern == 'rounded_top' else -1
    a = 100.
    b = a * (1 + sign * trend/100)
    c = b * (1 + sign * trend*ratio/100)
    extreme = c * (1 + spread/100) if sign == 1 else c / (1 + spread/100)
    d = c * (1 - sign * turn/100)
    closes = [a]
    for left, right in ((a, b), (b, c)):
        closes.extend(left + f * (right-left) for f in steps)
    closes.extend([(c+extreme)/2, extreme, (c+extreme)/2, c])
    closes.extend(c + f * (d-c) for f in steps)
    return bars(candles(closes))


@pytest.mark.parametrize('pattern', audit.PATTERNS)
@pytest.mark.parametrize('params,condition,accepted', [
    ({'trend': 3.}, 'trend_move', True), ({'trend': 3.0001}, 'trend_move', True),
    ({'trend': 2.9999}, 'trend_move', False),
    ({'ratio': .1}, 'slowing_range', True), ({'ratio': .09999}, 'slowing_range', False),
    ({'ratio': .7}, 'slowing_range', True), ({'ratio': .70001}, 'slowing_range', False),
    ({'spread': .9999}, 'flat_spread', True), ({'spread': 1.}, 'flat_spread', True),
    ({'spread': 1.0001}, 'flat_spread', False), ({'turn': 2.}, 'turn_move', True),
    ({'turn': 1.9999}, 'turn_move', False),
    ({'steps': (.6, .75, .9, 1.)}, 'trend_concentration', True),
    ({'steps': (.6001, .75, .9, 1.)}, 'trend_concentration', False),
    ({'steps': (.36, .35, .70, 1.)}, 'trend_steps', True),   # 한 번의 작은 역행
    ({'steps': (.5, .5, 1., 1.)}, 'trend_steps', False),
])
def test_documented_numeric_boundaries_and_jitter(pattern, params, condition, accepted):
    frame = make_frame(pattern, **params)
    result = audit.audit(frame)
    assert result['mismatch_count'] == 0 and result['full_windows_per_direction'] == 1
    case = audit.inspect_window(frame, '2022-01-17', pattern)
    assert case['checks'][condition] == accepted and bool(case['actual']) == accepted
    assert case['actual'] == case['expected'] and len(case['ohlc']) == 17


@pytest.mark.parametrize('pattern', audit.PATTERNS)
@pytest.mark.parametrize('closes', [
    list(range(110, 93, -1)), list(range(94, 111)), [100.]*17,
    [110., 108., 106., 104., 102., 100., 98., 96., 93., 96., 98., 100., 102., 104., 106., 108., 110.],
    CLOSES[:8] + [103.3, 106.2, 103.1, 106.2, 103.3] + CLOSES[13:],
])
def test_v_sideways_linear_and_repeated_extremes_have_measured_failures(pattern, closes):
    frame = frame_for(pattern, [], closes=closes)
    result = audit.audit(frame)
    side = result['directions'][pattern]
    assert result['mismatch_count'] == 0
    assert side['actual_watch_dates'] == side['watch_dates'] == []
    assert side['nearest'][0]['failed']
    assert sum(r['rejected'] for r in side['funnel']) == 1


@pytest.mark.parametrize('pattern', audit.PATTERNS)
@pytest.mark.parametrize('outside', [0., .001])
def test_audit_shows_whether_the_left_rim_was_crossed_before_observation(pattern, outside):
    frame = make_frame(pattern)
    top = pattern == 'rounded_top'
    boundary = frame.low.iloc[0] if top else frame.high.iloc[0]
    target = boundary-outside if top else boundary+outside
    left = frame.close.iloc[12]
    closes = list(frame.close[:13]) + [left + (target-left) * f for f in (.25, .5, .75, 1.)]
    sample = bars(candles(closes))
    result = audit.inspect_window(sample, '2022-01-17', pattern)
    assert result['checks']['boundary_held'] == (outside == 0)
    assert bool(result['actual']) == (outside == 0)
    assert result['expected'] == result['actual']


@pytest.mark.parametrize('pattern', audit.PATTERNS)
@pytest.mark.parametrize('tail,end', [
    ([(106.5, 107., 98., 99.)], 'broken'),
    ([TAIL[0], (113., 113.5, 109., 110.)], 'false_break'),
    ([(106.5, 107., 105., 106.5)] * 13, 'expired'),
])
def test_actual_tracking_matches_independent_break_failure_and_full_watch_deadline(pattern, tail, end):
    result = audit.audit(frame_for(pattern, tail))
    assert result['mismatch_count'] == 0 and result['directions'][pattern]['lifecycle'][end+'/ended'] == 1


@pytest.mark.parametrize('pattern', audit.PATTERNS)
def test_overlap_and_reset_block_only_the_reused_formation(pattern):
    overlapping = frame_for(pattern, [])
    top = pattern == 'rounded_top'
    for i in (4, 10):
        overlapping.loc[i, 'high' if top else 'low'] = 118. if top else 102.
    view = audit.inspect_window(overlapping, '2022-01-17', pattern)
    assert view['failed'] == ['distinct_from_retries'] and view['overlapping_tests'] and not view['actual']
    # 종료일 다음 봉부터 연달아 새 17봉을 쌓으면 이전 발생·접촉 상태와 독립된 두 번째 관찰이 된다.
    first = frame_for(pattern)
    second = frame_for(pattern)
    both = pd.concat([first, second], ignore_index=True)
    both['open_time'] = pd.date_range('2022-01-01', periods=len(both), tz='UTC')
    result = audit.audit(both)
    side = result['directions'][pattern]
    assert result['mismatch_count'] == 0
    assert side['watch_dates'] == side['actual_watch_dates'] == ['2022-01-17', '2022-02-07']
    assert side['failed_independently']['fresh_window'] == 16
    assert sum(r['rejected'] for r in side['funnel']) + len(side['watch_dates']) == result['full_windows_per_direction']
    assert audit.inspect_window(both, '2022-01-17', pattern) == audit.inspect_window(first, '2022-01-17', pattern)
    assert side['lifecycle']['candidate/new'] == 2 and side['lifecycle']['invalidated/ended'] == 2


@pytest.mark.parametrize('pattern,boundary', [('rounded_bottom', 111.), ('rounded_top', 109.)])
def test_ohlc_audit_finds_rounded_originals_and_rejects_bad_displayed_retest_and_deadline(monkeypatch, pattern, boundary):
    from app.services import dashboard, unified_signals
    from research.mvp_stabilization.ohlc_audit import audit_timeline
    from triple_examples import horizontal
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    frame = frame_for(pattern)
    levels = [horizontal(boundary)]
    rows = unified_signals.build_timeline(frame, levels)
    result = audit_timeline(frame, rows, levels)
    rule = 'neckline_short_retest' if pattern == 'rounded_top' else 'neckline_long_retest'
    assert result['counts']['failed'] == 0 and result['rules'][rule]['pass'] == 1
    index = 19 if pattern == 'rounded_top' else 18
    issued = deepcopy(rows[index])
    signal, = [s for s in issued['signals'] if s.get('rounded')]
    signal['rounded']['retest_on'] = rows[17]['date']
    signal['valid_through'] = signal['occurred_on']
    broken = audit_timeline(frame, [issued], levels)
    assert {f['rule'] for f in broken['failures']} == {'rounded_displayed_stage_prices_dates', 'published_candidate_deadline'}
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', False)
    off = audit_timeline(frame, unified_signals.build_timeline(frame, levels), levels)
    assert off['counts']['failed'] == 0 and all(not key.startswith('rounded') for key in off['rules'])


def test_ohlc_audit_checks_rounded_maintained_candidate_on_conflict_days_and_its_expiry(monkeypatch):
    from app.services import dashboard, unified_signals
    from research.mvp_stabilization.ohlc_audit import audit_timeline
    from triple_examples import horizontal
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    levels = [horizontal(112.7)]
    frame = frame_for('rounded_bottom', TAIL[:2] + [(112.4, 113.1, 111.3, 112.)] + [(112., 112.5, 111.5, 112.)]*9)
    rows = unified_signals.build_timeline(frame, levels)
    assert rows[20]['decision']['stage'] == 'conflict'
    assert any(s.get('rounded') and s['stage'] == 'expired' for s in rows[-2]['signals'])
    audit_result = audit_timeline(frame, rows, levels)
    assert audit_result['counts']['failed'] == 0
    for rule in ('conflict_current_id_long', 'conflict_current_id_short', 'conflict_two_live_sides',
                 'conflict_maintained_candidate_price', 'conflict_maintained_candidate_deadline', 'structure_expiry'):
        assert audit_result['rules'][rule]['pass'] > 0
