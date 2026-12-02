"""실제 일봉 엔진이 발행한 사건과 통합 요약의 방향·단계·출처를 대조한다."""
from datetime import date, datetime, timezone

import pandas as pd
import pytest
import requests
from fastapi.testclient import TestClient

from app.main import app
from app.services import breakout_signals, chart_structure, dashboard, double_top, rapid_drop_signals as drop
from app.services import rapid_drop_support_history as journal, rise_response, triple_structure, unified_signals as unified
import test_chart_structure as bottom_cases
import test_double_top as top_cases
from rise_examples import market_example
from test_rapid_drop_signals import BOUNCE, DOJI, HAMMER, synthetic_frame
from triple_examples import LIFECYCLE, frame_for, horizontal
from unified_examples import opposite_candidates


SOURCES = ('ENABLE_RAPID_DROP_SIGNALS', 'ENABLE_RISE_RESPONSE', 'ENABLE_BREAKOUT_RETEST',
           'ENABLE_CHART_STRUCTURE_SIGNALS', 'ENABLE_DOUBLE_TOP_SIGNALS', 'ENABLE_TRIPLE_STRUCTURE_SIGNALS')


def group_for(row, source_id, stage):
    matches = [s for s in row['signals'] if s['stage'] == stage and source_id in s['source_ids']]
    assert len(matches) == 1, (row['date'], stage, source_id, row['signals'])
    return matches[0]


def test_sharp_drop_manual_reversal_is_a_long_candidate_with_the_original_basis():
    frame = synthetic_frame(DOJI, BOUNCE, HAMMER)
    zone = dict(horizontal(96.), kind='zone', top=98.)
    level = drop.engine().Level(zone['key'], 96., 98., date(2022, 1, 1), date(2022, 6, 1), zone['support_id'])
    original = drop.build_timeline(frame, [level])['2022-01-06']
    candidate, = [s for s in original['signals'] if s['type'] == 'manual_first_long']
    assert original['market']['phase'] in ('sharp_drop', 'post_drop')
    row = unified.build_timeline(frame, [zone])[5]
    signal = group_for(row, candidate['id'], 'long_candidate')
    assert row['decision']['stage'] == 'long_candidate' and row['decision']['direction'] == 'long'
    assert signal['id'] in row['decision']['event_ids']
    assert signal['occurred_on'] == candidate['occurred_on'] and signal['reference_price'] == candidate['reference']['price']
    assert signal['evidence'] and signal['sources']


def test_rising_high_retry_failure_and_same_day_long_exit_remain_distinct():
    frame, line = market_example('high_retry'), horizontal(108.)
    original = rise_response.build_timeline(frame, [line])[6]
    failed, = [e for e in original['events'] if e['kind'] == 'high_retry_failed']
    loss, = [e for e in original['events'] if e['kind'] == 'support_break']
    row = unified.build_timeline(frame, [line])[6]
    assert group_for(row, failed['id'], 'watch')['direction'] == 'short'
    assert group_for(row, loss['id'], 'long_exit')['direction'] == 'neutral'
    assert not any(s['stage'] == 'short_candidate' for s in row['signals'])
    assert row['decision']['stage'] in ('watch', 'long_exit')


@pytest.mark.parametrize('pattern,check_day,retest_day,expected', [
    ('bottom', 10, 12, 'long_candidate'), ('top', 10, 13, 'short_candidate'),
])
def test_double_structure_close_then_separate_retest_candidate(pattern, check_day, retest_day, expected):
    if pattern == 'bottom':
        f = bottom_cases
        frame = f.bars(f.SETUP + [f.WICK, f.BREAK, f.ABOVE, f.RETEST, f.ABOVE, f.LOSS])
        engine, line = chart_structure, horizontal(110.)
    else:
        frame = top_cases.bars(top_cases.LIFECYCLE)
        engine, line = double_top, horizontal(100.)
    originals = engine.build_timeline(frame, [line])
    rows = unified.build_timeline(frame, [line])
    confirmed = originals[check_day - 1]['signal']
    row = rows[check_day - 1]
    signal = group_for(row, confirmed['id'], 'structure')
    assert signal['occurred_on'] == confirmed['occurred_on']
    assert expected not in {s['stage'] for s in row['signals']}
    original = originals[retest_day - 1]['signal']
    row = rows[retest_day - 1]
    candidate = group_for(row, original['id'], expected)
    assert original['linked_event_id'] in candidate['source_ids']
    assert row['decision']['stage'] == expected and candidate['id'] in row['decision']['event_ids']
    assert candidate['reference_price'] == original['reference_price']
    assert candidate['valid_through'] == original['valid_through'] and candidate['invalidation']


@pytest.mark.parametrize('pattern,engine,level,day,stage', [
    ('triple_bottom', chart_structure, 113.5, 17, 'long_candidate'),
    ('triple_top', double_top, 96.5, 18, 'short_candidate'),
])
def test_double_triple_and_original_retest_share_one_candidate_group(pattern, engine, level, day, stage):
    prices = LIFECYCLE.copy()
    prices[5] = (106., 113.5, 104., 108.)  # 두 구조 모두 첫 번째 되돌림을 넥라인으로 사용
    frame, drawings = frame_for(pattern, prices), [horizontal(level)]
    double = engine.build_timeline(frame, drawings)[day - 1]['signal']
    triple, = [s for s in triple_structure.build_timeline(frame, drawings)[day - 1]['signals'] if s['pattern'] == pattern]
    source, = [s for s in breakout_signals.build_timeline(frame, drawings)[day - 1]['events'] if s['type'] == stage]
    row = unified.build_timeline(frame, drawings)[day - 1]
    assert double['linked_event_id'] == triple['linked_event_id'] == source['id']
    group = group_for(row, source['id'], stage)
    assert {double['id'], triple['id'], source['id']} <= set(group['source_ids'])
    assert len(set(group['sources'])) >= 3
    assert len([s for s in row['signals'] if s['stage'] == stage and s['reference_price'] == level]) == 1


def test_conflicting_candidates_from_two_levels_keep_both_ids_and_no_directional_choice():
    frame, drawings = opposite_candidates()
    original = breakout_signals.build_timeline(frame, drawings)[-1]
    sources = [s for s in original['events'] if s['type'] in ('long_candidate', 'short_candidate')]
    assert {s['type'] for s in sources} == {'long_candidate', 'short_candidate'}
    row = unified.build_timeline(frame, drawings)[-1]
    assert row['decision']['stage'] == 'conflict' and row['decision']['direction'] == 'neutral'
    ids = {group_for(row, source['id'], source['type'])['id'] for source in sources}
    assert len(ids) == 2 and ids <= set(row['decision']['event_ids'])
    assert row['cautions']


def test_same_retest_touch_and_recovery_keep_the_touch_as_history_on_the_closing_bar():
    frame = bottom_cases.bars([(104, 105, 103, 104), (104, 105, 96, 98), (98, 101, 97, 100)])
    drawings = [horizontal(100.)]
    rise = {e['kind']: e['id'] for e in rise_response.build_timeline(frame, drawings)[-1]['events']}
    breakout = {e['type']: e['id'] for e in breakout_signals.build_timeline(frame, drawings)[-1]['events']}
    touch, recovery = rise['support_retest_touch'], rise['support_reclaimed']
    assert (touch, recovery) == (breakout['retest_below'], breakout['breakdown_failed'])
    row = unified.build_timeline(frame, drawings)[-1]
    recovered = group_for(row, recovery, 'watch')
    assert (row['decision']['stage'], row['decision']['direction']) == ('watch', 'long')
    assert row['decision']['event_ids'] == [recovered['id']]
    assert touch in recovered['related_ids']
    assert recovered['valid_through']
    # 같은 종가 회복도 PR #2 단독이면 당일 관찰, 돌파 엔진과 공유하면 재시험 대기다.
    source = rise_response.build_timeline(frame, drawings)[-1]
    from app.services import unified_decisions
    isolated = unified_decisions.summarize(rise=source, breakout=None, drop=None, triples=(), bottom=None, top=None,
                                           explain_lifetimes=True)
    standalone = group_for(isolated, recovery, 'watch')
    assert standalone['id'] in isolated['single_bar_ids'] and standalone['valid_through'] is None
    linked = unified_decisions.summarize(rise=source, breakout=breakout_signals.build_timeline(frame, drawings)[-1],
                                         drop=None, triples=(), bottom=None, top=None, explain_lifetimes=True)
    assert recovered['id'] not in linked['single_bar_ids']
    assert all(touch not in signal['source_ids'] for signal in row['signals'])


@pytest.mark.parametrize('expired', [False, True])
def test_ending_remains_traceable_and_stops_the_candidate(expired):
    f = bottom_cases
    prices = f.SETUP + [f.WICK, f.BREAK, f.ABOVE, f.RETEST] + ([f.ABOVE] * 9 if expired else [f.LOSS])
    frame = f.bars(prices)
    originals = chart_structure.build_timeline(frame)
    rows = unified.build_timeline(frame)
    candidate = originals[11]['signal']
    target = originals[-1]['signal']
    stage = 'expired' if expired else 'invalidated'
    assert target['kind'] == stage and target['previous_id'] == candidate['id']
    end = group_for(rows[-1], target['id'], stage)
    assert candidate['id'] in end['related_ids']
    assert not any(s['stage'] == 'long_candidate' and candidate['id'] in s['source_ids'] for s in rows[-1]['signals'])


def test_expired_retest_is_not_republished_while_rise_still_maintains_the_same_candidate():
    frame = top_cases.bars(top_cases.LIFECYCLE[:13] + [top_cases.HOLD] * 12)
    drawings = [top_cases.MANUAL]
    breakout = breakout_signals.build_timeline(frame, drawings)
    rise = rise_response.build_timeline(frame, drawings)
    combined = unified.build_timeline(frame, drawings)
    candidate, = [s for s in breakout[12]['events'] if s['type'] == 'short_candidate']
    expired, = [s for s in breakout[21]['events'] if s['type'] == 'expired']
    original = candidate['id']
    group = group_for(combined[12], original, 'short_candidate')
    assert group_for(combined[20], original, 'short_candidate')['id'] == group['id']
    assert original in group_for(combined[21], expired['id'], 'expired')['related_ids']
    for source, row in zip(rise[21:], combined[21:], strict=True):
        assert any(s['id'] == original and s['status'] == 'maintained' for s in source['details']['lifecycle'])
        assert not any(s['stage'] == 'short_candidate' and original in s['source_ids'] for s in row['signals'])


def test_every_prefix_and_source_id_is_unchanged_by_future_bars_or_future_drawings():
    frame = frame_for('triple_top')
    current = horizontal(97.)
    future = dict(horizontal(110.), key='manual:11:v1', support_id='manual:11', known_from='2022-02-01')
    original = unified.build_timeline(frame, [current])
    for stop in range(1, len(frame) + 1):
        assert unified.build_timeline(frame.iloc[:stop], [current, future]) == original[:stop]
    for row in original:
        groups = [s['id'] for s in row['signals']]
        assert len(groups) == len(set(groups))
        assert set(row['decision']['event_ids']) <= set(groups)


def test_off_has_no_io_and_on_does_not_change_individual_flags_or_write_drawings(monkeypatch):
    flags, path = dashboard.feature_flags, '/api/unified-signals'
    flags_before = {flag: False for flag in SOURCES}
    for flag in flags_before:
        monkeypatch.setattr(flags, flag, False)
    monkeypatch.setattr(flags, 'ENABLE_UNIFIED_SIGNALS', False)

    def forbidden(*args, **kwargs):
        pytest.fail('통합 요약에서 외부 요청·실제 도형 저장 또는 OFF 상태 데이터 접근을 시도했습니다.')

    monkeypatch.setattr(requests.sessions.Session, 'send', forbidden)
    monkeypatch.setattr(drop, 'capture_support_snapshot', forbidden)
    monkeypatch.setattr(journal, 'record_snapshot', forbidden)
    with TestClient(app) as client:
        with monkeypatch.context() as off:
            off.setattr(dashboard, '_get_base_data', forbidden)
            off.setattr(journal, 'load_drawing_versions', forbidden)
            payload = client.get(path, params={'date': '2022-01-05'}).json()
            assert not payload['enabled'] and not payload['signals']
        monkeypatch.setattr(flags, 'ENABLE_UNIFIED_SIGNALS', True)
        frame, drawings = opposite_candidates()
        monkeypatch.setattr(dashboard, '_get_base_data', lambda _: (frame, {}, []))
        monkeypatch.setattr(journal, 'load_drawing_versions', lambda **_: {
            'versions': drawings, 'status': 'recorded', 'warnings': [], 'unsupported_line_ids': []})
        actual = client.get(path, params={'date': '2022-01-05'})
        assert actual.status_code == 200
        payload = actual.json()
        assert payload['enabled'] and payload['decision']['stage'] == 'conflict'
        assert (payload['date'], payload['interval'], payload['symbol']) == ('2022-01-05', '1d', 'BTCUSDT')
        for flag, before in flags_before.items():
            assert getattr(flags, flag) is before

        def unreadable(**kwargs):
            raise journal.SupportHistoryError('도형 이력 잠김')

        monkeypatch.setattr(journal, 'load_drawing_versions', unreadable)
        incomplete = client.get(path, params={'date': '2022-01-05'}).json()
        assert incomplete['decision']['stage'] == 'unknown' and incomplete['warnings']
        today = datetime.now(timezone.utc).date()
        frame['open_time'] = pd.date_range(end=today, periods=len(frame), tz='UTC')
        unclosed = client.get(path, params={'date': str(today)})
        assert unclosed.status_code == 200 and unclosed.json()['decision']['stage'] == 'unknown'
        assert client.get(path, params={'date': '잘못된 날짜'}).status_code == 422


def test_plain_history_without_a_signal_and_unreadable_history_are_distinct():
    frame = bottom_cases.bars([(100, 100.3, 99.7, 100)] * 60)
    empty = unified.build_timeline(frame, [horizontal(50.)])[-1]
    unknown = unified.build_timeline(frame, [], history_available=False)[-1]
    assert empty['decision']['stage'] == 'none'
    assert unknown['decision']['stage'] == 'unknown' and unknown['decision']['direction'] == 'neutral'
    assert unknown['warnings']


def test_missing_volume_suppresses_only_that_evidence_and_missing_price_defers_decision():
    frame, drawings = opposite_candidates()
    no_volume = frame.copy()
    no_volume.loc[4, 'volume'] = float('nan')
    row = unified.build_timeline(no_volume, drawings)[-1]
    assert row['context']['volume_ratio'] is None and row['decision']['stage'] == 'conflict'
    no_price = frame.copy()
    no_price.loc[4, 'close'] = float('nan')
    unavailable = unified.build_timeline(no_price, drawings)[-1]
    assert unavailable['decision']['stage'] == 'unknown' and unavailable['warnings']


def test_drawing_end_invalidates_one_candidate_under_the_shared_rise_and_breakout_id():
    frame = top_cases.bars(top_cases.LIFECYCLE[:13] + [top_cases.HOLD] * 3)
    drawings = [dict(top_cases.MANUAL, through='2022-01-14')]
    rise_day = rise_response.build_timeline(frame, drawings)[14]
    breakout_day = breakout_signals.build_timeline(frame, drawings)[14]
    original, = [e for e in rise_day['events'] if e['kind'] == 'support_candidate_ended']
    end, = [e for e in breakout_day['events'] if e['type'] == 'version_ended']
    assert original['id'] == end['id'] and original['lifecycle'] == 'invalidated'

    rows = unified.build_timeline(frame, drawings)
    merged, = [s for s in rows[14]['signals'] if original['id'] in s['source_ids']]
    assert merged['id'] == original['id']
    assert (merged['stage'], merged['status']) == ('invalidated', 'ended')
    assert {'rise', 'breakout'} <= set(merged['sources'])
    assert original['related'] in merged['related_ids']
    for row in rows[14:]:
        assert all(original['related'] not in s['source_ids'] for s in row['signals'] if s['stage'] == 'short_candidate')
