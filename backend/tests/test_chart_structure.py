"""합성 UTC 일봉으로 저점 방어, 넥라인 종가 돌파, 후속 시험의 발행 시점을 검사한다."""
from datetime import datetime, timezone

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import breakout_signals, chart_structure as structure, dashboard
from app.services import rapid_drop_signals, rapid_drop_support_history as journal, rise_response


# 3일 첫 저점 100(5일 확인), 6일 넥라인 110, 8일 저점 방어.
SETUP = [(111, 112, 108, 109), (109, 110, 105, 106), (106, 107, 100, 101),
         (101, 105, 101, 104), (104, 107, 103, 106), (106, 110, 104, 108),
         (108, 109, 104, 105), (105, 106, 100.5, 102)]
WICK = (102, 111, 101.5, 110)
BREAK = (110, 113, 108, 112)
ABOVE = (112, 113, 110.5, 111)
RETEST = (111, 113, 109.8, 110)
LOSS = (110, 111, 108, 109)
MANUAL = dict(support_id='manual:7', key='manual:7:v1', kind='horizontal', bottom=110., top=110.,
              known_from='2022-01-01', through='2022-06-01')


def bars(prices):
    frame = pd.DataFrame(prices, columns=['open', 'high', 'low', 'close'], dtype=float)
    frame['open_time'] = pd.date_range('2022-01-01', periods=len(frame), tz='UTC')
    frame['volume'] = 100.
    return frame


def issued(rows):
    return [(row['date'], e['kind']) for row in rows for e in row['events']]


def test_observation_close_confirmation_then_later_retest_and_invalidation():
    frame = bars(SETUP + [WICK, BREAK, ABOVE, RETEST, ABOVE, LOSS])
    frame.loc[7, 'volume'] = 240.
    rows = structure.build_timeline(frame)
    assert issued(rows) == [('2022-01-08', 'low_retry'), ('2022-01-10', 'double_bottom_confirmed'),
                            ('2022-01-12', 'neckline_retest'), ('2022-01-14', 'invalidated')]
    watch, confirmed, candidate, ended = [event for r in rows for event in r['events']]
    assert watch['first_low'] == dict(date='2022-01-03', confirmed_on='2022-01-05', price=100.)
    assert watch['neckline'] == dict(date='2022-01-06', price=110.)
    assert watch['retry_low'] == dict(date='2022-01-08', price=100.5)
    assert (watch['reference_price'], watch['invalid_below'], candidate['invalid_below']) == (100, 100, 110)
    assert rows[8]['signal'] == dict(watch, status='maintained')  # 꼬리 초과·같은 종가
    assert rows[12]['signal'] == dict(candidate, status='maintained')
    assert confirmed['previous_id'] == watch['id'] and candidate['previous_id'] == confirmed['id']
    assert ended['previous_id'] == candidate['id'] and ended['status'] == 'ended'
    assert len({e['structure_id'] for e in (watch, confirmed, candidate, ended)}) == 1
    assert candidate['breakout_on'] == confirmed['occurred_on']
    assert watch['after_drop'] is True
    assert rows[7]['context']['volume_ratio'] == pytest.approx(2.4)
    assert rows[7]['context']['market'] == rise_response.build_timeline(frame)[7]['market']


@pytest.mark.parametrize('test_low,test_close,expected', [
    (99., 100., 'low_retry'), (101., 101., 'low_retry'), (98.99, 101., None),
    (101.01, 102., None), (99.9, 99.99, 'low_broken'),
])
def test_low_band_and_defended_close(test_low, test_close, expected):
    row = structure.build_timeline(bars(SETUP[:-1] + [(105, 106, test_low, test_close)]))[-1]
    assert [e['kind'] for e in row['events']] == ([expected] if expected else [])
    if expected == 'low_broken':
        assert row['signal']['status'] == 'ended' and row['signal']['previous_id'] is None


def test_lookalikes_need_a_rebound_and_separate_lows():
    # 유사한 두 저점 중간의 반등이 3%에 못 미친다.
    start = [(102, 103, 101.5, 102), (102, 102.5, 101., 101.5), (101.5, 102, 100, 101)]
    between = [(101, 102, 100.5, 101.5), (101.5, 102.5, 101, 102),
               (102, 102.99, 101.5, 102.5), (102.5, 102.8, 101.5, 102)]
    retry = (102, 102.8, 100, 101)
    assert not issued(structure.build_timeline(bars(start + between + [retry])))
    between[2] = (102, 103, 101.5, 102.5)
    assert issued(structure.build_timeline(bars(start + between + [retry])))[0][1] == 'low_retry'
    assert not issued(structure.build_timeline(bars(SETUP[:6] + [SETUP[-1]])))  # 4봉 간격
    # 30봉 간격까지, 31봉에서는 이전 첫 저점을 쓰지 않는다.
    flat = [(105, 106, 104, 105)]
    for gap, expected in [(30, True), (31, False)]:
        rows = structure.build_timeline(bars(SETUP[:-1] + flat * (gap - 5) + [SETUP[-1]]))
        assert bool(rows[-1]['events']) is expected


def test_gentle_double_bottom_keeps_bearish_ema_as_context():
    # 완만한 하락으로 EMA를 준비하고 같은 W의 가격 폭을 줄여 급락 조건을 피한다.
    warmup = [(125 - i * 0.3, 125.5 - i * 0.3, 124.5 - i * 0.3, 124.9 - i * 0.3)
              for i in range(65)]
    gentle = [tuple(100 + (value - 100) * .4 for value in candle) for candle in SETUP + [BREAK, RETEST]]
    rows = structure.build_timeline(bars(warmup + gentle))
    watch = rows[-3]
    assert watch['signal']['kind'] == 'low_retry' and not watch['signal']['after_drop']
    assert watch['context']['ema_regime'] == 'bearish' and watch['context']['drop_phase'] == 'normal'
    assert rows[-1]['signal']['kind'] == 'neckline_retest'


def test_broken_first_low_and_failed_breakout_close_the_attempt_once():
    broken = (102, 104, 98, 99)
    rows = structure.build_timeline(bars(SETUP + [broken, WICK, BREAK]))
    assert [k for _, k in issued(rows)] == ['low_retry', 'low_broken']
    assert rows[-1]['signal'] is None
    rows = structure.build_timeline(bars(SETUP + [BREAK, LOSS, BREAK, RETEST]))
    assert [k for _, k in issued(rows)] == ['low_retry', 'double_bottom_confirmed', 'false_breakout']
    assert rows[9]['signal']['previous_id'] == rows[8]['signal']['id'] and rows[-1]['signal'] is None


@pytest.mark.parametrize('stage,tail,still_valid,limit,last_day_action,next_stage', [
    ('low_retry', [], (104, 106, 103, 104), structure.CONFIRM_WAIT_BARS, BREAK, 'double_bottom_confirmed'),
    ('double_bottom_confirmed', [BREAK], ABOVE, structure.STAGE_LIMITS['double_bottom_confirmed'],
     RETEST, 'neckline_retest'),
    ('neckline_retest', [BREAK, RETEST], ABOVE, structure.STAGE_LIMITS['neckline_retest'], LOSS, 'invalidated'),
])
def test_stage_deadlines_include_last_bar_then_expire(stage, tail, still_valid, limit, last_day_action, next_stage):
    prefix = SETUP + tail
    on_time = structure.build_timeline(bars(prefix + [still_valid] * (limit - 1) + [last_day_action]))
    assert on_time[-1]['signal']['kind'] == next_stage
    late = structure.build_timeline(bars(prefix + [still_valid] * limit + [last_day_action, ABOVE]))
    original = late[len(prefix) - 1]['signal']
    assert original['kind'] == stage and original['valid_through'] == late[-3]['date']
    assert late[-2]['events'][0]['kind'] == 'expired'
    assert late[-2]['signal']['previous_id'] == original['id'] and late[-1]['signal'] is None


def test_matching_breakout_candidate_and_ending_link_to_original_ids():
    frame = bars(SETUP + [WICK, BREAK, ABOVE, RETEST, ABOVE, LOSS])
    rows = structure.build_timeline(frame, [MANUAL])
    originals = breakout_signals.build_timeline(frame, [MANUAL])
    for i, kind in [(11, 'long_candidate'), (13, 'invalidated')]:
        event, = [e for e in originals[i]['events'] if e['type'] == kind]
        assert rows[i]['signal']['linked_event_id'] == event['id']
        assert rows[i]['signal']['publication'] == 'linked' and not rows[i]['events']
    assert rows[12]['signal']['linked_event_id'] == rows[11]['signal']['linked_event_id']
    different = dict(MANUAL, kind='zone', bottom=109.)
    independent = structure.build_timeline(frame, [different])[11]['events']
    assert len(independent) == 1 and independent[0]['linked_event_id'] is None


def test_new_first_low_can_start_a_separate_structure_after_failure():
    restarted = SETUP + [(102, 104, 98, 99)] + SETUP + [BREAK]
    rows = structure.build_timeline(bars(restarted))
    watches = [row['signal'] for row in rows if row['events'] and row['signal']['kind'] == 'low_retry']
    assert [s['first_low']['date'] for s in watches] == ['2022-01-03', '2022-01-12']
    assert watches[0]['structure_id'] != watches[1]['structure_id']
    assert rows[-1]['signal']['previous_id'] == watches[1]['id']


def test_same_confirmed_swing_low_break_is_linked_to_rise_response():
    # 앞선 95보다 높은 첫 저점 100은 기존 상승 대응에서도 이미 확인한 지지다.
    prior = [(105, 106, 104, 105), (104, 105, 101, 103), (103, 104, 95, 99),
             (99, 105, 98, 104), (104, 109, 102, 108), (108, 114, 106, 111)]
    frame = bars(prior + SETUP[:-1] + [(105, 106, 99, 99.5)])
    original, = [e for e in rise_response.build_timeline(frame)[-1]['events']
                 if e['kind'] == 'support_break' and e.get('source') == 'swing_low']
    row = structure.build_timeline(frame)[-1]
    assert row['signal']['kind'] == 'low_broken' and row['signal']['linked_event_id'] == original['id']
    assert row['signal']['first_low']['date'] == original['pivot_date'] and not row['events']


def test_future_bars_and_later_drawings_preserve_each_closed_prefix():
    frame = bars(SETUP + [WICK, BREAK, ABOVE, RETEST, LOSS, BREAK, ABOVE])
    rows = structure.build_timeline(frame, [MANUAL])
    future = dict(MANUAL, key='manual:8:v1', support_id='manual:8', known_from='2022-04-01')
    for n in range(1, len(frame) + 1):
        assert structure.build_timeline(frame.iloc[:n], [MANUAL, future]) == rows[:n]
    ids = [e['id'] for r in rows for e in r['events']]
    assert len(ids) == len(set(ids))


def test_volume_is_only_supporting_evidence():
    frame = bars(SETUP + [BREAK, RETEST])
    rows = structure.build_timeline(frame)
    missing = structure.build_timeline(frame.drop(columns='volume'))
    assert [r['signal'] for r in missing] == [r['signal'] for r in rows]
    assert all(r['context']['volume_ratio'] is None for r in missing)
    frame.loc[6, 'volume'] = float('nan')
    partial = structure.build_timeline(frame)
    assert issued(partial) == issued(rows) and partial[-1]['context']['volume_ratio'] is None


def test_flag_off_skips_data_and_history_and_on_rejects_unclosed_day(monkeypatch):
    client = TestClient(app)
    path = '/api/chart-structure'
    flags = dashboard.feature_flags
    monkeypatch.setattr(flags, 'ENABLE_CHART_STRUCTURE_SIGNALS', False)
    with monkeypatch.context() as mp:
        forbidden = lambda *args, **kwargs: pytest.fail('OFF에서 저장소 또는 시세에 접근했습니다.')
        mp.setattr(rapid_drop_signals, 'closed_daily_through', forbidden)
        mp.setattr(journal, 'load_drawing_versions', forbidden)
        response = client.get(path, params={'date': '2022-01-08'}).json()
        assert response['enabled'] is False and not response['events'] and response['context'] is None
    monkeypatch.setattr(flags, 'ENABLE_CHART_STRUCTURE_SIGNALS', True)
    today = datetime.now(timezone.utc).date()
    frame = bars(SETUP)
    frame['open_time'] = pd.date_range(end=today, periods=len(frame), tz='UTC')
    monkeypatch.setattr(dashboard, '_get_base_data', lambda _: (frame, {}, []))
    assert client.get(path, params={'date': str(today)}).status_code == 422
    assert client.get(path, params={'date': '잘못된 날짜'}).status_code == 422


def test_chart_api_independent_of_other_flags_and_history_failure(monkeypatch):
    frame = bars(SETUP + [BREAK, RETEST])
    monkeypatch.setattr(dashboard, '_get_base_data', lambda _: (frame, {}, []))
    flags = dashboard.feature_flags
    monkeypatch.setattr(flags, 'ENABLE_CHART_STRUCTURE_SIGNALS', True)
    for flag in ('ENABLE_RISE_RESPONSE', 'ENABLE_RAPID_DROP_SIGNALS', 'ENABLE_BREAKOUT_RETEST'):
        monkeypatch.setattr(flags, flag, False)
    monkeypatch.setattr(rapid_drop_signals, 'capture_support_snapshot',
                        lambda: pytest.fail('자동 구조 조회가 개인 도형 이력 기록을 요청했습니다.'))
    client = TestClient(app)
    query = {'date': frame.open_time.iloc[-1].date().isoformat()}
    path = '/api/chart-structure'
    before = client.get(path, params=query).json()
    assert before['enabled'] and before['signal']['kind'] == 'neckline_retest'
    assert before['events'] == [before['signal']] and not before['warnings']
    assert (before['date'], before['symbol'], before['interval']) == (query['date'], 'BTCUSDT', '1d')

    def unavailable(**kwargs):
        raise journal.SupportHistoryError('잠긴 이력')

    monkeypatch.setattr(journal, 'load_drawing_versions', unavailable)
    after = client.get(path, params=query).json()
    assert after['signal']['id'] == before['signal']['id'] and after['signal']['publication'] == 'pending'
    assert after['warnings'] and not after['events']
