"""마감일의 위치·스윙·후보 재시험 설명을 각각의 원본 자료와 대조한다."""
import math

from app.services import rise_response, unified_signals
from test_chart_structure import ABOVE, BREAK, RETEST, SETUP, WICK, bars
from test_double_top import HOLD, LIFECYCLE, MANUAL
from test_rapid_drop_signals import BOUNCE, DOJI, HAMMER, synthetic_frame
from triple_examples import horizontal


def test_first_close_preserves_candle_facts_without_asserting_a_continuing_trend():
    frame = bars([(100, 106, 99, 105), (105, 108, 104, 107)])
    rows = unified_signals.build_timeline(frame)
    first = rows[0]
    assert first['market']['label'] == '시장 방향 미확인 · 첫 마감봉'
    assert '장대양봉' in first['market']['evidence']
    assert not any('유지' in item for item in first['market']['evidence'])
    assert rows[1]['market']['label'] != first['market']['label']
    assert unified_signals.build_timeline(frame.iloc[:1]) == [first]


def test_swing_slopes_use_only_pivots_confirmed_by_the_selected_close():
    closes = [110, 108, 100, 105, 111, 115, 111, 107, 103, 105, 112, 116, 114, 110, 106]
    frame = bars([(p, p+1, p-1, p) for p in closes])
    rows = unified_signals.build_timeline(frame)
    assert rows[9]['context']['swing_slopes'] == []
    low, = rows[10]['context']['swing_slopes']
    assert (low['kind'], low['start']['date'], low['end']['date'], low['end']['confirmed_on']) == (
        'low', '2022-01-03', '2022-01-09', '2022-01-11')
    assert low['bars'] == 6 and low['price_per_bar'] == (102 - 99) / 6
    assert rows[12]['context']['swing_slopes'] == [low]
    high, same_low = rows[13]['context']['swing_slopes']
    assert same_low == low and high['kind'] == 'high' and math.isclose(high['price_per_bar'], 1/6)
    assert rows[:11] == unified_signals.build_timeline(frame.iloc[:11])


def test_new_zone_cannot_claim_a_cross_before_its_first_observation():
    frame = bars([(98, 99, 97, 98), (104, 106, 103, 104), (104, 105, 99, 99.5)])
    zone = dict(horizontal(100), kind='zone', top=101, known_from='2022-01-02')
    rows = unified_signals.build_timeline(frame, [zone])
    assert zone['key'] not in rows[0]['context']['levels'][0]
    assert '상방 이탈' not in rows[1]['context']['levels'][0]
    reaction, = rows[2]['context']['levels']
    for text in ('100.00~101.00', '하방 이탈', '당일 봉 접촉', '고가 105.00', '저가 99.00', '종가 99.50'):
        assert text in reaction


def test_retest_dates_come_from_the_contact_and_survive_candidate_maintenance():
    frame = bars(LIFECYCLE[:13] + [HOLD, HOLD])
    source = rise_response.build_timeline(frame, [MANUAL])
    issue, = [e for e in source[12]['events'] if e['kind'] == 'support_retest_short']
    assert issue['touch_date'] < issue['date']
    rows = unified_signals.build_timeline(frame, [MANUAL])
    for row in rows[12:]:
        event, = [s for s in row['signals'] if issue['id'] in s['source_ids']]
        assert event['retest_on'] == issue['touch_date'] and event['occurred_on'] == issue['date']
    bottom = unified_signals.build_timeline(bars(SETUP + [WICK, BREAK, ABOVE, RETEST, ABOVE]))
    for row in bottom[-2:]:
        event, = [s for s in row['signals'] if s['stage'] == 'long_candidate']
        assert event['retest_on'] == event['occurred_on'] == bottom[-2]['date']


def test_first_drop_reaction_does_not_invent_a_followup_retest():
    frame = synthetic_frame(DOJI, BOUNCE, HAMMER)
    zone = dict(horizontal(96.), kind='zone', top=98.)
    row = unified_signals.build_timeline(frame, [zone])[5]
    first, = [s for s in row['signals'] if s['stage'] == 'long_candidate']
    assert first['retest_on'] is None


def test_a_swing_support_candidate_keeps_its_own_touch_without_a_breakout_alias(frozen_daily_data):
    frame = frozen_daily_data.iloc[:21]
    original = rise_response.build_timeline(frame)
    issue, = [e for e in original[-2]['events'] if e['kind'] == 'support_retest_short']
    row = unified_signals.build_timeline(frame)[-1]
    maintained, = [s for s in row['signals'] if s['id'] == issue['id']]
    assert maintained['sources'] == ['rise'] and maintained['status'] == 'maintained'
    assert maintained['retest_on'] == issue['touch_date'] < row['date']
