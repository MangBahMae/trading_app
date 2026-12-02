"""트리플바텀·트리플탑의 서로 다른 세 봉, 마감 확인, 기존 사건 연결을 검사한다."""
from datetime import datetime, timezone
from math import log

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import breakout_signals, chart_structure, dashboard, double_top
from app.services import rapid_drop_signals, rapid_drop_support_history as journal, triple_structure as triple
from triple_examples import AWAY, BOTTOM_SETUP, BREAK, LIFECYCLE, RECLAIM, WICK, frame_for, horizontal


PATTERNS = ('triple_bottom', 'triple_top')
SETUP_DATES = ['2022-01-03', '2022-01-08', '2022-01-13']


def selected(row, pattern):
    matches = [s for s in row['signals'] if s['pattern'] == pattern]
    assert len(matches) <= 1
    return matches[0] if matches else None


@pytest.mark.parametrize('pattern,neck,candidate_day', [('triple_bottom', 113., 17), ('triple_top', 97., 18)])
def test_distinct_extremes_conservative_neckline_then_confirmation_then_later_retest(pattern, neck, candidate_day):
    frame = frame_for(pattern)
    frame.loc[12, 'volume'] = 240.
    rows = triple.build_timeline(frame)
    states = [selected(r, pattern) for r in rows]
    assert all(s is None for s in states[:12])
    watch, confirmed, candidate, end = [states[i - 1] for i in (13, 15, candidate_day, 20)]
    assert [s['kind'] for s in (watch, confirmed, candidate, end)] == ['watch', 'confirmed', 'candidate', 'invalidated']
    assert [p['date'] for p in watch['tests']] == SETUP_DATES
    assert watch['tests'][0]['confirmed_on'] == '2022-01-05'
    assert [p['date'] for p in watch['turns']] == ['2022-01-06', '2022-01-11']
    assert watch['neckline'] == dict(date='2022-01-11', price=neck)
    assert states[13]['id'] == watch['id'] and states[13]['status'] == 'maintained'
    assert candidate['breakout_on'] == confirmed['occurred_on'] == '2022-01-15'
    assert candidate['retest_on'] == '2022-01-17' and candidate['occurred_on'] == f'2022-01-{candidate_day}'
    assert candidate['previous_id'] == confirmed['id'] and end['previous_id'] == candidate['id']
    assert len({s['structure_id'] for s in (watch, confirmed, candidate, end)}) == 1
    if pattern == 'triple_top':
        assert confirmed['long_exit']['occurred_on'] == confirmed['occurred_on']
        assert states[16]['kind'] == 'confirmed' and states[16]['status'] == 'maintained'
    else:
        assert confirmed['long_exit'] is None
    assert not watch['long_exit'] and end['status'] == 'ended'
    context = rows[12]['context']
    n = context['slope_bars']
    assert context['slope_recent'] == pytest.approx(log(frame.close[12] / frame.close[12 - n]) / n)
    assert context['volume_ratio'] == pytest.approx(2.4)
    ids = [e['id'] for row in rows for e in row['events']]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize('pattern', PATTERNS)
def test_first_turn_can_supply_the_neckline_and_same_double_stages_link(pattern):
    prices = LIFECYCLE.copy()
    prices[5] = (106, 113.5, 104, 108)  # 첫 번째 되돌림이 두 번째보다 크다.
    frame = frame_for(pattern, prices)
    rows = triple.build_timeline(frame)
    double = (chart_structure if pattern == 'triple_bottom' else double_top).build_timeline(frame)
    watch = selected(rows[12], pattern)
    assert watch['neckline']['date'] == '2022-01-06'
    assert watch['neckline']['price'] == (113.5 if pattern == 'triple_bottom' else 96.5)
    assert double[7]['signal']['id'] in watch['related_event_ids']
    for i in (14, 16 if pattern == 'triple_bottom' else 17):
        signal = selected(rows[i], pattern)
        original = double[i]['signal']
        assert signal['publication'] == 'linked' and signal['linked_event_id'] in (original['id'], original['linked_event_id'])
        assert signal['id'] not in [e['id'] for e in rows[i]['events']]
    assert double[7] == (chart_structure if pattern == 'triple_bottom' else double_top).build_timeline(frame.iloc[:8])[-1]


@pytest.mark.parametrize('pattern,level,kind,day', [
    ('triple_bottom', 113., 'long_candidate', 17), ('triple_top', 97., 'short_candidate', 18),
])
def test_original_breakout_candidate_is_the_only_new_decision_at_the_same_level(pattern, level, kind, day):
    frame = frame_for(pattern)
    version = horizontal(level)
    rows = triple.build_timeline(frame, [version])
    originals = breakout_signals.build_timeline(frame, [version])
    event, = [e for e in originals[day - 1]['events'] if e['type'] == kind]
    signal = selected(rows[day - 1], pattern)
    assert signal['publication'] == 'linked' and signal['linked_event_id'] == event['id']
    assert not [e for e in rows[day - 1]['events'] if e['pattern'] == pattern]
    other = triple.build_timeline(frame, [horizontal(level + 0.1)])
    assert selected(other[day - 1], pattern)['linked_event_id'] != event['id']


@pytest.mark.parametrize('pattern', PATTERNS)
def test_distinct_swings_require_enough_bars_and_two_actual_departures(pattern):
    # 두 번째 시험 후 같은 가격대에서 여러 날 머물거나 같은 가격대를 재접촉하기만 한다.
    flat = (100.6, 101., 100.1, 100.5)
    for prices in (BOTTOM_SETUP[:8] + [flat] * 12,
                   BOTTOM_SETUP[:8] + [(102, 102.4, 101.7, 102.)] * 4 + BOTTOM_SETUP[-1:],
                   BOTTOM_SETUP[:11] + BOTTOM_SETUP[-1:]):
        assert not any(selected(r, pattern) for r in triple.build_timeline(frame_for(pattern, prices)))
    # 두 번째와 세 번째 사이의 허용 간격은 5~30봉이다.
    away = (105, 106, 104, 105)
    for extra, valid in ((0, True), (25, True), (26, False)):
        prices = BOTTOM_SETUP[:-1] + [away] * extra + BOTTOM_SETUP[-1:]
        assert bool(selected(triple.build_timeline(frame_for(pattern, prices))[-1], pattern)) is valid


@pytest.mark.parametrize('pattern,column,lower,upper', [
    ('triple_bottom', 'low', 99., 101.), ('triple_top', 'high', 108.9, 111.1),
])
def test_third_test_accepts_band_endpoints_but_needs_a_defended_close(pattern, column, lower, upper):
    for value, expected in ((lower, True), (upper, True), (lower - .01, False), (upper + .01, False)):
        frame = frame_for(pattern, BOTTOM_SETUP)
        frame.loc[12, column] = value
        assert bool(selected(triple.build_timeline(frame)[-1], pattern)) is expected
    frame = frame_for(pattern, BOTTOM_SETUP)
    if pattern == 'triple_bottom':
        frame.loc[12, ['low', 'close']] = [99.5, 99.9]
    else:
        frame.loc[12, ['high', 'close']] = [110.5, 110.1]
    assert not selected(triple.build_timeline(frame)[-1], pattern)


@pytest.mark.parametrize('pattern', PATTERNS)
def test_fourth_and_fifth_contacts_do_not_reissue_the_same_watch(pattern):
    # 한 구조가 넥라인 확인을 기다리는 동안 같은 구간을 추가로 두 번 왕복한다.
    rows = triple.build_timeline(frame_for(pattern, BOTTOM_SETUP[:8] + BOTTOM_SETUP[8:] * 3))
    current = selected(rows[-1], pattern)
    assert current['kind'] == 'watch' and current['status'] == 'maintained'
    assert [p['date'] for p in current['tests']] == SETUP_DATES
    assert [(r['date'], e['kind']) for r in rows for e in r['events'] if e['pattern'] == pattern] == [
        ('2022-01-13', 'watch')]


@pytest.mark.parametrize('pattern', PATTERNS)
def test_second_leg_measures_the_excursion_from_the_actual_second_test(pattern):
    frame = frame_for(pattern, BOTTOM_SETUP)
    if pattern == 'triple_bottom':
        frame.loc[7, 'low'] = 101.
        frame.loc[8:11, ['open', 'high', 'low', 'close']] = [
            (102, 102.5, 101.5, 102), (102, 103, 101.5, 102.8),
            (102.8, 103, 102, 102.5), (102.5, 102.8, 102, 102.4)]
        column, threshold = 'high', 101. * 1.03
    else:
        frame.loc[7, 'high'] = 108.9
        frame.loc[8:11, ['open', 'high', 'low', 'close']] = [
            (108, 108.6, 107.7, 108.3), (108.3, 108.7, 106.5, 107.8),
            (107.8, 108.2, 107.2, 107.9), (107.9, 108.8, 107.5, 108.)]
        column, threshold = 'close', 108.9 * .98
    # 첫 저점 100이나 첫 고점 110 기준으로만 충분한 움직임은 두 번째 구간을 충족하지 않는다.
    assert selected(triple.build_timeline(frame)[-1], pattern) is None
    frame.loc[9, column] = threshold
    watch = selected(triple.build_timeline(frame)[-1], pattern)
    assert watch['kind'] == 'watch' and [p['date'] for p in watch['tests']] == SETUP_DATES


@pytest.mark.parametrize('pattern', PATTERNS)
def test_broken_first_level_or_false_cross_ends_the_attempt_without_candidate(pattern):
    breach = (102, 103, 97, 98)
    normal = (103, 105, 102, 104)
    for tail, expected in (([breach, normal], 'broken'), ([WICK, BREAK, RECLAIM, normal], 'false_break')):
        rows = triple.build_timeline(frame_for(pattern, BOTTOM_SETUP + tail))
        ended = selected(rows[-2], pattern)
        assert ended['kind'] == expected and ended['status'] == 'ended'
        assert selected(rows[-1], pattern) is None
        assert not any(e['kind'] == 'candidate' and e['pattern'] == pattern for r in rows for e in r['events'])
    # 두 번째 시험 전에 기준가를 이탈하면 옛 첫 점으로 세 번째 시험을 발행할 수 없다.
    prices = BOTTOM_SETUP.copy()
    prices[6] = breach
    assert not selected(triple.build_timeline(frame_for(pattern, prices))[-1], pattern)


@pytest.mark.parametrize('pattern', PATTERNS)
@pytest.mark.parametrize('stage,limit', [('watch', 12), ('confirmed', 8), ('candidate', 8)])
def test_stage_expires_once_after_inclusive_deadline(pattern, stage, limit):
    setup_length = {'watch': 13, 'confirmed': 15, 'candidate': 17 if pattern == 'triple_bottom' else 18}[stage]
    flat = (105, 106, 104, 105) if stage == 'watch' else AWAY
    prices = LIFECYCLE[:setup_length] + [flat] * (limit + 2)
    rows = triple.build_timeline(frame_for(pattern, prices))
    opened = selected(rows[setup_length - 1], pattern)
    assert opened['kind'] == stage and opened['valid_through'] == rows[-3]['date']
    assert selected(rows[-3], pattern)['id'] == opened['id']
    expired = selected(rows[-2], pattern)
    assert expired['kind'] == 'expired' and expired['previous_id'] == opened['id']
    assert expired['status'] == 'ended' and selected(rows[-1], pattern) is None


@pytest.mark.parametrize('pattern,level', [('triple_bottom', 113.), ('triple_top', 97.)])
def test_each_closed_prefix_and_older_double_signals_survive_future_bars_and_lines(pattern, level):
    frame = frame_for(pattern)
    known = horizontal(level)
    future = dict(known, support_id='manual:9', key='manual:9:v1', known_from='2022-02-01')
    rows = triple.build_timeline(frame, [known])
    for n in range(1, len(frame) + 1):
        assert triple.build_timeline(frame.iloc[:n], [known, future]) == rows[:n]
    double = chart_structure if pattern == 'triple_bottom' else double_top
    same_history = double.build_timeline(frame.iloc[:8], [known])
    older = double.build_timeline(frame, [known, future])
    assert older[:8] == same_history and same_history[-1]['events']


def test_api_default_off_no_io_and_closed_day_rejection(monkeypatch):
    client, flags, path = TestClient(app), dashboard.feature_flags, '/api/triple-structure'
    monkeypatch.setattr(flags, 'ENABLE_TRIPLE_STRUCTURE_SIGNALS', False)

    def forbidden(*args, **kwargs):
        pytest.fail('OFF 상태 저장소 조회 또는 개인 도형 기록 시도')

    with monkeypatch.context() as m:
        m.setattr(rapid_drop_signals, 'closed_daily_through', forbidden)
        m.setattr(journal, 'load_drawing_versions', forbidden)
        result = client.get(path, params={'date': '2022-01-13'}).json()
        assert not result['enabled'] and result['signals'] == result['events'] == [] and result['context'] is None
    monkeypatch.setattr(flags, 'ENABLE_TRIPLE_STRUCTURE_SIGNALS', True)
    monkeypatch.setattr(rapid_drop_signals, 'capture_support_snapshot', forbidden)
    frame = frame_for('triple_bottom')
    monkeypatch.setattr(dashboard, '_get_base_data', lambda _: (frame, {}, []))
    result = client.get(path, params={'date': '2022-01-13'}).json()
    assert result['enabled'] and result['date'] == '2022-01-13'
    assert selected(result, 'triple_bottom')['kind'] == 'watch'

    def unavailable(**kwargs):
        raise journal.SupportHistoryError('도형 이력 조회 실패')

    monkeypatch.setattr(journal, 'load_drawing_versions', unavailable)
    pending = client.get(path, params={'date': '2022-01-17'}).json()
    assert pending['warnings'] and selected(pending, 'triple_bottom')['publication'] == 'pending'
    assert not pending['events']
    today = datetime.now(timezone.utc).date()
    frame['open_time'] = pd.date_range(end=today, periods=len(frame), tz='UTC')
    assert client.get(path, params={'date': str(today)}).status_code == 422
    assert client.get(path, params={'date': '잘못된 날짜'}).status_code == 422
