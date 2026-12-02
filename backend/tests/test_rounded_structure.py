"""둥근 구조의 최초 인지 시점과 단계별 마감 가격을 합성 일봉으로 대조한다."""
import pytest

from app.services import chart_structure, double_top, rounded_structure as rounded
from rounded_examples import CLOSES, TAIL, frame_for
from triple_examples import frame_for as triple_frame, horizontal

PATTERNS = ('rounded_bottom', 'rounded_top')


def selected(rows, pattern):
    return [s for row in rows for s in row['signals'] if s['pattern'] == pattern]


@pytest.mark.parametrize('pattern', PATTERNS)
def test_closed_phases_first_issue_and_separate_confirmation_and_retest(pattern):
    frame = frame_for(pattern)
    rows = rounded.build_timeline(frame)
    signals = selected(rows, pattern)
    assert all(not row['signals'] for row in rows[:16])
    watch, confirm, touch, following, end = signals
    bottom = pattern == 'rounded_bottom'
    candidate = touch if bottom else following
    assert watch['kind'] == 'watch' and confirm['kind'] == 'confirmed' and candidate['kind'] == 'candidate'
    assert following['status'] == ('maintained' if bottom else 'new')
    assert touch['status'] == ('new' if bottom else 'maintained')
    assert watch['formation_start'] == '2022-01-01' and watch['detected_on'] == '2022-01-17'
    assert watch['neckline'] == dict(date='2022-01-01', price=111. if bottom else 109.)
    assert watch['detected_close'] == frame.close.iloc[16]
    assert watch['invalidation']['price'] == (frame.low[:17].min() if bottom else frame.high[:17].max())
    assert [p['stage'] for p in watch['phases']] == ['trend', 'slowing', 'flat', 'turn']
    assert [(p['start_on'], p['end_on']) for p in watch['phases']] == [
        ('2022-01-01', '2022-01-05'), ('2022-01-05', '2022-01-09'),
        ('2022-01-09', '2022-01-13'), ('2022-01-13', '2022-01-17')]
    for i, p in enumerate(watch['phases']):
        a, b = frame.close.iloc[i*4], frame.close.iloc[(i+1)*4]
        assert (p['start_price'], p['end_price']) == (a, b)
        assert p['change_pct'] == pytest.approx(100 * (b-a) / a)
    assert watch['breakout_on'] is None and confirm['breakout_on'] == '2022-01-18'
    assert confirm['retest_on'] is None and candidate['retest_on'] == '2022-01-19'
    assert candidate['occurred_on'] == ('2022-01-19' if bottom else '2022-01-20')
    assert candidate['invalidation'] == dict(price=watch['neckline']['price'], comparison='lt' if bottom else 'gte')
    assert end['kind'] == 'invalidated' and end['status'] == 'ended'
    assert end['previous_id'] == candidate['id'] and end['retest_on'] == candidate['retest_on']
    for state in signals:
        for field in ('structure_id', 'formation_start', 'detected_on', 'detected_close', 'phases', 'neckline', 'extreme'):
            assert state[field] == watch[field]
        assert state['close'] == frame.loc[frame.open_time.dt.strftime('%Y-%m-%d') == state['occurred_on'], 'close'].item()
    assert len({e['id'] for row in rows for e in row['events']}) == 4


@pytest.mark.parametrize('pattern', PATTERNS)
@pytest.mark.parametrize('shape', [
    [110.] * 17, list(range(110, 93, -1)), list(range(94, 111)),
    [110., 109., 108., 107., 106., 105., 104., 103., 99., 103., 104., 105., 106., 107., 108., 109., 110.],
    CLOSES[:-4] + [103.4, 103.5, 103.6, 106.5],
    CLOSES[:8] + [103.3, 106.2, 103.1, 106.2, 103.3] + CLOSES[13:],
    CLOSES[:5] + [105.2] * 3 + CLOSES[8:],
])
def test_flat_v_trend_single_jump_and_repeated_turns_are_not_curves(pattern, shape):
    assert all(not r['signals'] for r in rounded.build_timeline(frame_for(pattern, [], closes=shape)))


@pytest.mark.parametrize('pattern', ('triple_bottom', 'triple_top'))
def test_independent_multi_test_examples_are_not_rounded(pattern):
    assert all(not r['signals'] for r in rounded.build_timeline(triple_frame(pattern)))


@pytest.mark.parametrize('pattern', PATTERNS)
def test_wick_and_boundary_equality_do_not_confirm_early(pattern):
    frame = frame_for(pattern, [(106.5, 113., 106., 111.), *TAIL])
    rows = rounded.build_timeline(frame)
    states = selected(rows, pattern)
    assert states[1]['kind'] == 'watch' and states[1]['status'] == 'maintained'
    assert states[2]['kind'] == 'confirmed' and states[2]['breakout_on'] == '2022-01-19'
    assert states[2]['retest_on'] is None


@pytest.mark.parametrize('pattern', PATTERNS)
def test_watch_break_false_confirmation_and_deadlines(pattern):
    def last(tail):
        row = rounded.build_timeline(frame_for(pattern, tail))[-1]
        return selected([row], pattern)[0]

    broken = last([(106.5, 107., 98., 99.)])
    assert broken['kind'] == 'broken' and broken['status'] == 'ended'
    failed = last([TAIL[0], (113., 113.3, 109., 110.)])
    assert failed['kind'] == 'false_break' and failed['retest_on'] is None
    wait = (106.5, 107., 105., 106.5)
    hold = (114.1, 114.6, 113.8, 114.1)
    for tail, daily, limit, stage in (([], wait, 12, 'watch'), ([TAIL[0]], hold, 8, 'confirmed'),
                                     (TAIL[:2 if pattern == 'rounded_bottom' else 3], hold, 8, 'candidate')):
        last_valid = last(tail + [daily] * limit)
        end = last(tail + [daily] * (limit + 1))
        assert last_valid['kind'] == stage and last_valid['status'] == 'maintained'
        assert end['occurred_on'] > last_valid['valid_through']
        assert end['kind'] == 'expired' and end['previous_id'] == last_valid['id']


@pytest.mark.parametrize('pattern', PATTERNS)
def test_complete_prefixes_volume_short_history_and_stable_ids(pattern):
    frame = frame_for(pattern)
    rows = rounded.build_timeline(frame)
    for n in range(1, len(frame) + 1):
        assert rounded.build_timeline(frame.iloc[:n]) == rows[:n]
    assert rounded.build_timeline(frame.iloc[:0]) == []
    missing = rounded.build_timeline(frame.drop(columns='volume'))
    for actual, expected in zip(missing, rows, strict=True):
        assert actual['signals'] == expected['signals'] and actual['events'] == expected['events']
        assert actual['context']['volume_ratio'] is None
    after_end = rounded.build_timeline(frame_for(pattern, TAIL + [(110., 110.5, 109.5, 110.)] * 18))
    assert after_end[:len(rows)] == rows
    assert not any(r['signals'] for r in after_end[len(rows):])
    gap = frame.drop(index=8).reset_index(drop=True)
    # 공통 원본 입력기는 불연속 시세를 거부한다. 통합 API가 이를 판단 보류로 변환한다.
    with pytest.raises(ValueError, match='일봉'):
        rounded.build_timeline(gap)


@pytest.mark.parametrize('pattern,boundary', [('rounded_bottom', 111.), ('rounded_top', 109.)])
def test_links_require_same_point_break_contact_and_issue_and_history(pattern, boundary):
    frame = frame_for(pattern)
    point = horizontal(boundary)
    base = rounded.build_timeline(frame, [point])
    candidate, = [e for e in selected(base, pattern) if e['kind'] == 'candidate' and e['status'] == 'new']
    assert candidate['publication'] == 'linked' and candidate['linked_event_id']
    assert all(e['id'] != candidate['id'] for row in base for e in row['events'])
    assert selected(base, pattern)[-1]['linked_event_id']
    if pattern == 'rounded_top':
        confirm = selected(base, pattern)[1]
        caution = confirm['long_exit']
        assert caution['id'].startswith(confirm['structure_id'] + ':long_exit:')
        assert caution['linked_event_id'] and caution['id'] != caution['linked_event_id']
    zone = dict(point, kind='zone')
    zone['bottom' if pattern == 'rounded_bottom' else 'top'] += -1. if pattern == 'rounded_bottom' else 1.
    different = rounded.build_timeline(frame, [zone])
    own, = [e for e in selected(different, pattern) if e['kind'] == 'candidate' and e['status'] == 'new']
    assert own['publication'] == 'independent' and own['linked_event_id'] is None
    pending = rounded.build_timeline(frame, history_available=False)
    assert all(s['publication'] == 'pending' for s in selected(pending, pattern) if s['kind'] == 'candidate')


@pytest.mark.parametrize('pattern', PATTERNS)
@pytest.mark.parametrize('points,expected', [
    ([(4, 102.), (10, 102.)], False),       # 같은 평탄 구간을 가른 두 시험
    ([(2, 101.), (7, 101.25)], True),      # 평탄 구간 시작 전의 별도 두 시험
    ([(2, 101.), (10, 101.8)], True),      # 첫 시험은 당시 평탄 구간의 실제 저가 범위 밖
])
def test_same_side_discrete_tests_must_share_the_flat_dates_and_prices_to_suppress(pattern, points, expected):
    frame = frame_for(pattern, [])
    top = pattern == 'rounded_top'
    pivot = 'high' if top else 'low'
    for index, price in points:
        frame.loc[index, pivot] = 220-price if top else price
    original = (double_top if top else chart_structure).build_timeline(frame)
    assert any(r['signal'] and r['signal']['kind'] == pivot + '_retry' for r in original)
    states = selected(rounded.build_timeline(frame), pattern)
    assert bool(states) == expected
    if expected:
        assert [s['kind'] for s in states] == ['watch']


def test_long_exit_and_short_candidate_only_link_matching_original_stage_dates_and_price():
    frame = frame_for('rounded_top')

    def track(price, touch):
        tracker, bars = rounded.RoundedTracker(True), []
        result = []
        for index, bar, market, breakout, context in chart_structure.iter_structure_inputs(frame, ()):
            bars.append(bar)
            originals = []
            if index in (17, 19):
                # 동일 마감일에 원본 더블탑이 가져올 수 있는 확인과 후속 후보를 구분한다.
                confirmed = index == 17
                original = dict(id='other-confirm' if confirmed else 'other-candidate', status='new',
                                kind='double_top_confirmed' if confirmed else 'neckline_retest_short',
                                occurred_on=market['date'], breakdown_on='2022-01-18', retest_on=touch,
                                neckline=dict(date='2022-01-03', price=price), linked_event_id=None, previous_id=None,
                                long_exit=dict(id='original-exit', occurred_on=market['date'],
                                               linked_event_id=None) if confirmed else None)
                originals.append(original)
            event = tracker.advance(index, bars, market, breakout, context, True, originals)
            if event and event['status'] != 'maintained':
                result.append(event)
        return result

    _, confirm, candidate, _ = track(109., '2022-01-19')
    assert confirm['long_exit']['linked_event_id'] == 'original-exit'
    assert confirm['long_exit']['id'] != 'original-exit'
    assert candidate['linked_event_id'] == 'other-candidate'
    _, confirm, candidate, _ = track(108.99, '2022-01-19')
    assert confirm['long_exit']['linked_event_id'] is None and candidate['linked_event_id'] is None
    assert track(109., '2022-01-18')[2]['linked_event_id'] is None
