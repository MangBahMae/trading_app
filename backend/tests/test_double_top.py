"""UTC 마감봉만 사용해 고점 관찰·롱 종료 주의·더블탑 확인·후속 숏 후보를 구분한다."""
from datetime import datetime, timezone

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import breakout_signals, dashboard, double_top as top
from app.services import rapid_drop_signals, rapid_drop_support_history as journal, rise_response
from test_chart_structure import bars


# 3일 첫 고점 110, 5일 스윙 확인, 6일 넥라인 100, 8일 고점 재시도.
SETUP = [(100, 102, 99, 101), (101, 106, 100, 105), (105, 110, 104, 109),
         (109, 109.2, 105, 106.5), (106.5, 107, 102, 103), (103, 105, 100, 101.5),
         (101.5, 105, 101, 104), (104, 109.8, 103.5, 108.5)]
PEAK_FAIL = (108.5, 109, 102.5, 103)
BREAK = (103, 104, 98, 99)
BELOW = (99, 99.8, 97, 98)
TOUCH = (98, 100.5, 97.9, 99)
REJECT = (99, 99.5, 96, 97.5)
HOLD = (97.5, 99, 97, 98.5)
RECOVER = (98.5, 101.2, 98, 100)
LIFECYCLE = SETUP + [PEAK_FAIL, BREAK, BELOW, TOUCH, REJECT, HOLD, RECOVER]
MANUAL = dict(support_id='manual:7', key='manual:7:v1', kind='horizontal', bottom=100., top=100.,
              known_from='2022-01-01', through='2022-06-01')


def test_normal_top_separates_watch_exit_confirmation_touch_and_candidate():
    frame = bars(LIFECYCLE)
    frame.loc[7, 'volume'] = 230.
    rows = top.build_timeline(frame)
    assert all(not r['signal'] for r in rows[:7])
    assert [(r['date'], e['kind']) for r in rows for e in r['events']] == [
        ('2022-01-08', 'high_retry'), ('2022-01-10', 'double_top_confirmed'),
        ('2022-01-13', 'neckline_retest_short'), ('2022-01-15', 'invalidated')]
    watch, failed, confirmed, candidate, ended = [rows[i]['signal'] for i in (7, 8, 9, 12, 14)]
    assert watch['first_high'] == dict(date='2022-01-03', price=110, confirmed_on='2022-01-05')
    assert watch['neckline'] == dict(date='2022-01-06', price=100)
    assert watch['retry_high'] == dict(date='2022-01-08', price=109.8) and watch['after_surge']
    assert not watch['long_exit'] and not failed['long_exit'] and candidate['long_exit'] is None
    assert watch['invalidation'] == dict(price=pytest.approx(111.1), comparison='gt')
    assert confirmed['reference_price'] == 100 and candidate['invalidation'] == dict(price=100, comparison='gte')
    assert confirmed['long_exit']['occurred_on'] == confirmed['breakdown_on'] == '2022-01-10'
    assert confirmed['retest_on'] is None and rows[11]['signal']['retest_on'] == '2022-01-12'
    assert not rows[11]['events'] and rows[11]['signal']['status'] == 'maintained'
    assert candidate['retest_on'] == '2022-01-12' and rows[13]['signal'] == dict(candidate, status='maintained')
    chain = [watch, failed, confirmed, candidate, ended]
    assert [s['previous_id'] for s in chain] == [None] + [s['id'] for s in chain[:-1]]
    assert len({s['structure_id'] for s in chain}) == 1
    rise = rise_response.build_timeline(frame)[7]
    assert rows[7]['context']['market'] == rise['market']
    for field in ('ema_regime', 'price_phase', 'price_direction', 'surge_context', 'surge_sources', 'candle_shape'):
        assert rows[7]['context'][field] == rise['details']['market'][field]
    assert rows[7]['context']['volume_ratio'] == pytest.approx(2.3)
    missing = top.build_timeline(frame.drop(columns='volume'))
    assert [r['signal'] for r in missing] == [r['signal'] for r in rows]
    assert all(r['context']['volume_ratio'] is None for r in missing)


def test_shared_peak_failure_then_upward_release_use_the_rise_ids():
    # 원래 재시도보다 살짝 높은 후속 고점을 PR #2가 선택한다.
    higher = (108.5, 110.3, 106, 109.5)
    frame = bars(SETUP + [higher, PEAK_FAIL, (103, 112, 102, 112)])
    rows, originals = top.build_timeline(frame), rise_response.build_timeline(frame)
    failure = next(e for e in originals[9]['events'] if e['kind'] == 'high_retry_failed')
    release = next(e for e in originals[10]['events'] if e['kind'] == 'high_watch_released')
    assert failure['retry_day'] == '2022-01-09'
    assert rows[9]['signal']['peak_failure']['retry_day'] == failure['retry_day']
    assert rows[9]['signal']['retry_high']['date'] == '2022-01-08'
    for index, kind, original in [(9, 'high_retry_failed', failure), (10, 'high_broken', release)]:
        signal = rows[index]['signal']
        assert signal['kind'] == kind and signal['linked_event_id'] == original['id']
        assert signal['publication'] == 'linked' and not rows[index]['events']
    assert rows[9]['signal']['valid_through'] == rows[7]['signal']['valid_through']


def test_simultaneous_peak_failure_and_neckline_break_keep_both_facts():
    rows = top.build_timeline(bars(SETUP + [BREAK]))
    confirmed, = rows[-1]['events']
    assert confirmed['kind'] == 'double_top_confirmed' and confirmed['long_exit']
    assert confirmed['peak_failure']['date'] == confirmed['occurred_on']
    assert confirmed['retest_on'] is None


def test_later_rise_failure_enriches_the_selected_day_without_downgrading_the_top():
    deep_wick = (104, 109.8, 97, 108.5)
    frame = bars(SETUP[:-1] + [deep_wick, BREAK, (99, 99.5, 95, 96)])
    rows = top.build_timeline(frame)
    confirmed = rows[-2]['signal']
    assert confirmed['kind'] == 'double_top_confirmed' and confirmed['peak_failure'] is None
    assert rows[-2] == top.build_timeline(frame.iloc[:-1])[-1]
    current = rows[-1]['signal']
    assert current['id'] == confirmed['id'] and current['status'] == 'maintained'
    original = next(e for e in rise_response.build_timeline(frame)[-1]['events'] if e['kind'] == 'high_retry_failed')
    assert current['peak_failure']['id'] == original['id'] and rows[-1]['events'] == []


@pytest.mark.parametrize('high,expected', [(108.9, True), (111.1, True), (108.89, False), (111.11, False)])
def test_retry_band_endpoints(high, expected):
    row = top.build_timeline(bars(SETUP[:-1] + [(104, high, 103, 108)]))[-1]
    assert bool(row['signal']) is expected


def test_requires_separate_peaks_closed_pullback_and_known_intraday_order():
    flat = (104, 105, 103, 104)
    for gap, expected in [(4, False), (5, True), (30, True), (31, False)]:
        prefix = SETUP[:6] + [flat] * (gap - 4)
        assert bool(top.build_timeline(bars(prefix + SETUP[-1:]))[-1]['signal']) is expected
    # 중간 저가만 2% 아래로 내려가고 중간 종가는 모두 기준보다 높다.
    shallow = SETUP[:3] + [(109, 109.5, 106, 108.5)] * 4 + [(108.5, 109.9, 107, 109)]
    assert not top.build_timeline(bars(shallow))[-1]['signal']
    shallow[5] = (108.5, 109, 106, 107.8)
    assert top.build_timeline(bars(shallow))[-1]['signal']['kind'] == 'high_retry'
    assert not top.build_timeline(bars(SETUP[:-1] + [(104, 109.8, 98, 99)]))[-1]['signal']


def test_wick_and_equal_close_do_not_confirm_and_reclaim_ends_false_break():
    wick = (108.5, 109, 98, 100)
    rows = top.build_timeline(bars(SETUP + [wick, BREAK, RECOVER, BELOW]))
    assert rows[8]['signal']['kind'] in top.WATCH and rows[8]['signal']['breakdown_on'] is None
    assert rows[9]['signal']['kind'] == 'double_top_confirmed'
    assert rows[10]['signal']['kind'] == 'false_breakdown' and rows[10]['signal']['status'] == 'ended'
    assert rows[11]['signal'] is None
    # 첫 고점 위 허용 폭의 종가 경계는 포함, 초과 마감에 종료한다.
    rows = top.build_timeline(bars(SETUP + [(108.5, 112, 108, 111.1), (111.1, 112, 110, 111.11)]))
    assert rows[-2]['signal']['kind'] == 'high_retry' and rows[-1]['signal']['kind'] == 'high_broken'


def test_retest_from_below_or_later_rejection_and_recovery_priority():
    immediate = (99, 101, 97, 98)
    from_above = (101, 102, 97, 98)
    rows = top.build_timeline(bars(SETUP + [BREAK, immediate]))
    assert rows[-1]['signal']['kind'] == 'neckline_retest_short'
    assert rows[-1]['signal']['retest_on'] == rows[-1]['date']
    for tail in ([from_above, REJECT], [BELOW, (98, 100, 97, 98)]):
        rows = top.build_timeline(bars(SETUP + [BREAK] + tail))
        assert rows[-1]['signal']['kind'] == 'double_top_confirmed' and not rows[-1]['events']
    recovers = top.build_timeline(bars(SETUP + [BREAK, RECOVER]))[-1]
    assert recovers['signal']['kind'] == 'false_breakdown'


@pytest.mark.parametrize('prefix,hold,last_action,limit,kind', [
    (SETUP + [PEAK_FAIL], (103, 105, 102, 103), BREAK, top.CONFIRM_WAIT_BARS - 1, 'double_top_confirmed'),
    (SETUP + [BREAK], BELOW, (98, 101, 96, 97), top.RETEST_WAIT_BARS, 'neckline_retest_short'),
    (SETUP + [BREAK, (99, 101, 97, 98)], HOLD, RECOVER, top.CANDIDATE_DISPLAY_BARS, 'invalidated'),
])
def test_each_deadline_is_inclusive_and_expires_once(prefix, hold, last_action, limit, kind):
    on_time = top.build_timeline(bars(prefix + [hold] * (limit - 1) + [last_action]))
    assert on_time[-1]['signal']['kind'] == kind
    late = top.build_timeline(bars(prefix + [hold] * limit + [last_action, hold]))
    assert late[len(prefix) - 1]['signal']['valid_through'] == late[-3]['date']
    assert late[-2]['signal']['kind'] == 'expired' and late[-1]['signal'] is None


@pytest.mark.parametrize('version', [MANUAL, dict(MANUAL, kind='zone', top=101.)])
def test_same_neckline_decision_uses_existing_candidate_and_long_exit(version):
    frame = bars(LIFECYCLE)
    rows = top.build_timeline(frame, [version])
    originals = breakout_signals.build_timeline(frame, [version])
    exit_event = next(e for e in originals[9]['events'] if e['type'] == 'long_exit')
    assert rows[9]['signal']['long_exit']['linked_event_id'] == exit_event['id']
    candidate = next(e for e in originals[12]['events'] if e['type'] == 'short_candidate')
    assert rows[12]['signal']['linked_event_id'] == candidate['id'] and not rows[12]['events']
    assert rows[13]['signal']['linked_event_id'] == candidate['id'] and not rows[13]['events']
    if version['top'] == 100:
        end = next(e for e in originals[14]['events'] if e['type'] == 'invalidated')
        assert rows[14]['signal']['linked_event_id'] == end['id'] and not rows[14]['events']
    else:
        assert rows[14]['events'][0]['kind'] == 'invalidated'  # 존 전체는 아직 회복하지 않았다.
    other = top.build_timeline(frame, [dict(MANUAL, bottom=100.1, top=100.1)])
    assert other[12]['events'][0]['kind'] == 'neckline_retest_short'


def test_same_swing_support_candidate_and_recovery_link_without_drawings():
    prior = [(103, 104, 101, 102), (102, 103, 99, 100), (100, 101, 94, 96),
             (96, 101, 95.5, 100), (100, 103, 99, 102), (102, 104, 100.5, 103)]
    frame = bars(prior + LIFECYCLE)
    rows, originals = top.build_timeline(frame), rise_response.build_timeline(frame)
    for index, kind in [(15, 'support_break'), (18, 'support_retest_short'), (20, 'support_reclaimed')]:
        original = next(e for e in originals[index]['events'] if e['kind'] == kind and e['source'] == 'swing_low')
        signal = rows[index]['signal']
        if kind == 'support_break':
            assert signal['long_exit']['linked_event_id'] == original['id']
        else:
            assert signal['linked_event_id'] == original['id'] and not rows[index]['events']


def test_future_bars_or_later_drawings_do_not_change_any_prefix_or_reissue_ids():
    frame = bars(LIFECYCLE)
    future = dict(MANUAL, key='manual:9:v1', support_id='manual:9', known_from='2022-04-01')
    for versions in ([], [MANUAL]):
        rows = top.build_timeline(frame, versions)
        for n in range(1, len(frame) + 1):
            assert top.build_timeline(frame.iloc[:n], [*versions, future]) == rows[:n]
        issued = [e['id'] for r in rows for e in r['events']]
        assert len(issued) == len(set(issued))
    restarted = top.build_timeline(bars(LIFECYCLE + SETUP + [BREAK]))
    watches = [e for r in restarted for e in r['events'] if e['kind'] == 'high_retry']
    assert len({e['structure_id'] for e in watches}) == 2


def test_off_no_io_closed_dates_only_and_history_failure_holds_publication(monkeypatch):
    client, flags, path = TestClient(app), dashboard.feature_flags, '/api/double-top'
    day = '2022-01-13'
    monkeypatch.setattr(flags, 'ENABLE_DOUBLE_TOP_SIGNALS', False)
    with monkeypatch.context() as mp:
        def forbidden(*args, **kwargs):
            pytest.fail('OFF에서 저장소를 조회하거나 개인 도형을 기록했습니다.')
        mp.setattr(rapid_drop_signals, 'closed_daily_through', forbidden)
        mp.setattr(journal, 'load_drawing_versions', forbidden)
        assert client.get(path, params={'date': day}).json()['enabled'] is False
    monkeypatch.setattr(flags, 'ENABLE_DOUBLE_TOP_SIGNALS', True)
    for flag in ('ENABLE_CHART_STRUCTURE_SIGNALS', 'ENABLE_RISE_RESPONSE', 'ENABLE_BREAKOUT_RETEST'):
        monkeypatch.setattr(flags, flag, False)
    frame = bars(LIFECYCLE)
    monkeypatch.setattr(dashboard, '_get_base_data', lambda _: (frame, {}, []))
    monkeypatch.setattr(rapid_drop_signals, 'capture_support_snapshot', forbidden)
    result = client.get(path, params={'date': day}).json()
    assert result['date'] == day and result['signal']['kind'] == 'neckline_retest_short'
    assert result['events'] == [result['signal']] and not result['warnings']

    def unavailable(**kwargs):
        raise journal.SupportHistoryError('도형 이력 잠김')

    monkeypatch.setattr(journal, 'load_drawing_versions', unavailable)
    pending = client.get(path, params={'date': day}).json()
    assert pending['signal']['publication'] == 'pending' and pending['warnings'] and not pending['events']
    today = datetime.now(timezone.utc).date()
    frame['open_time'] = pd.date_range(end=today, periods=len(frame), tz='UTC')
    assert client.get(path, params={'date': str(today)}).status_code == 422
    assert client.get(path, params={'date': 'invalid'}).status_code == 422
