"""통합 A~E 기대표. 후보 판정 함수를 기댓값으로 호출하지 않고 마감 OHLC·당시 도형에 대조한다."""
from math import log

import pytest

from app.services import dashboard, unified_signals
import test_chart_structure as bottom
import test_double_top as top
from rise_examples import market_example
from rounded_examples import frame_for as rounded_frame
from test_rapid_drop_signals import BOUNCE, DOJI, HAMMER, RED, synthetic_frame
from triple_examples import frame_for as triple_frame, horizontal
from unified_examples import opposite_candidates


@pytest.fixture(autouse=True)
def observation_profile(monkeypatch):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', True)


def by_stage(row, stage, source=None):
    return [s for s in row['signals'] if s['stage'] == stage and (not source or source in s['sources'])]


def test_a_same_doji_only_support_known_before_close_issues_first_long():
    frame = synthetic_frame(DOJI, RED)
    zone = dict(horizontal(96.), kind='zone', top=98.)
    bar = frame.iloc[5]
    assert bar.open == bar.close == 97 and bar.low < 96 <= bar.close <= 98 < bar.high
    rows = unified_signals.build_timeline(frame, [zone])
    observed = rows[5]
    first, = by_stage(observed, 'long_candidate', 'rapid_drop')
    assert first['status'] == 'new' and first['reference_price'] == bar.close
    assert first['occurred_on'] == observed['date'] and first['id'] in observed['decision']['event_ids']
    assert '첫 반응' in first['label'] and '급락 국면 지속' in observed['cautions']
    assert frame.iloc[6].close < zone['bottom']
    assert any(first['id'] in s['related_ids'] for s in by_stage(rows[6], 'invalidated'))
    for versions in ([], [dict(zone, known_from='2022-01-07')]):
        shape = unified_signals.build_timeline(frame, versions)[5]
        assert (shape['decision']['stage'], shape['decision']['direction']) == ('watch', 'neutral')
        assert shape['context']['candle_shape'] == '도지' and '급락 국면 지속' in shape['cautions']
        assert not by_stage(shape, 'long_candidate') and shape['context']['explanations']['volume']['ratio'] == 3
    prior_loss = dict(horizontal(100.), key='manual:8:v1', support_id='manual:8')
    conflict = unified_signals.build_timeline(frame, [zone, prior_loss])[5]
    assert frame.iloc[3].close > 100 > frame.iloc[4].close and bar.high < 100
    assert conflict['decision']['stage'] == 'conflict' and '급락 국면 지속' in conflict['cautions']
    assert first['id'] in conflict['decision']['event_ids']


def test_b_opposing_candle_without_a_broken_support_is_only_a_caution():
    frame = market_example('surge_doji')
    prior, today = frame.iloc[3], frame.iloc[4]
    assert prior.close / prior.open > 1.035 and abs(today.close - today.open) < .1
    assert today.volume >= prior.volume / 2
    row = unified_signals.build_timeline(frame)[4]
    assert (row['decision']['stage'], row['decision']['event_ids']) == ('none', [])
    assert '상승 중 반대 일봉 캔들 주의 · 매물소진' in row['cautions']
    assert not by_stage(row, 'long_exit') and not by_stage(row, 'short_candidate')


def test_b_opposing_candle_weakens_existing_long_without_ending_or_reissuing_it():
    frame = bottom.bars([(98, 99, 97, 98), (98, 103, 97, 102), (102, 104, 99.5, 103),
                         (103, 108, 102.5, 107), (107, 107.7, 106.5, 107.03)])
    reference = 100.
    assert frame.iloc[1].close > reference and frame.iloc[2].low <= reference <= frame.iloc[2].close
    assert frame.iloc[3].close / frame.iloc[3].open > 1.035 and frame.iloc[4].low > reference
    rows = unified_signals.build_timeline(frame, [horizontal(reference)])
    issued, = by_stage(rows[2], 'long_candidate')
    kept, = by_stage(rows[4], 'long_candidate')
    assert (kept['id'], kept['occurred_on'], kept['status']) == (issued['id'], rows[2]['date'], 'maintained')
    assert '기존 롱 후보 근거 약화 · 반대 일봉 캔들 · 매물소진' in rows[4]['cautions']
    assert not by_stage(rows[4], 'short_candidate') and not by_stage(rows[4], 'long_exit')


def test_b_broken_support_and_failed_high_retry_do_not_imply_new_short():
    frame = market_example('high_retry')
    assert frame.iloc[5].high == pytest.approx(109.8) and frame.iloc[6].close < frame.iloc[5].low
    assert frame.iloc[5].close > 108 > frame.iloc[6].close
    assert frame.iloc[7].high >= 108 > frame.iloc[7].close > frame.iloc[6].close
    rows = unified_signals.build_timeline(frame, [horizontal(108.)])
    assert by_stage(rows[6], 'long_exit', 'rise')
    assert any('고점 재시도 실패' in s['label'] for s in by_stage(rows[6], 'watch', 'rise'))
    assert not by_stage(rows[6], 'short_candidate') and not by_stage(rows[7], 'short_candidate')


@pytest.mark.parametrize('pattern,watch,cross,touch,issue,neck', [
    ('double_bottom', 8, 10, 12, 12, 110.), ('double_top', 8, 10, 12, 13, 100.),
    ('triple_bottom', 13, 15, 17, 17, 113.), ('triple_top', 13, 15, 17, 18, 97.),
    ('rounded_bottom', 17, 18, 19, 19, 111.), ('rounded_top', 17, 18, 19, 20, 109.),
])
def test_c_structure_needs_closed_break_and_later_ohlc_retest(pattern, watch, cross, touch, issue, neck):
    if pattern == 'double_bottom':
        frame = bottom.bars(bottom.SETUP + [bottom.WICK, bottom.BREAK, bottom.ABOVE, bottom.RETEST])
    elif pattern == 'double_top':
        frame = bottom.bars(top.LIFECYCLE)
    elif pattern.startswith('triple_'):
        frame = triple_frame(pattern)
    else:
        frame = rounded_frame(pattern)
    rows = unified_signals.build_timeline(frame, [horizontal(neck)])
    is_bottom = pattern.endswith('bottom')
    stage = 'long_candidate' if is_bottom else 'short_candidate'
    before, crossing, contact, issuing = (frame.iloc[d-1] for d in (cross-1, cross, touch, issue))
    assert (before.close <= neck < crossing.close) if is_bottom else (before.close >= neck > crossing.close)
    assert touch > cross > watch and contact.low <= neck <= contact.high
    if is_bottom:
        assert issuing.close >= neck
    else:
        assert issuing.close < neck and issuing.close < frame.iloc[issue-2].close
    assert by_stage(rows[watch-1], 'watch', pattern)
    assert by_stage(rows[cross-1], 'structure', pattern)
    assert all(not by_stage(row, stage, pattern) for row in rows[:issue-1])
    candidate, = by_stage(rows[issue-1], stage, pattern)
    assert candidate['reference_price'] == neck and candidate['retest_on'] == rows[touch-1]['date']
    assert 'breakout' in candidate['sources'] and len(candidate['source_ids']) == len(set(candidate['source_ids']))
    same_bar = by_stage(rows[issue-1], stage)
    assert all(set(candidate['source_ids']).isdisjoint(s['source_ids']) for s in same_bar if s is not candidate)
    if pattern == 'double_bottom':
        independent, = [s for s in same_bar if s['sources'] == ['rapid_drop']]
        assert '첫 반응' in independent['label'] and independent['reference_price'] == neck


def test_c_projected_trend_price_changes_daily_and_wide_crossing_bar_cannot_retest_itself():
    frame = bottom.bars([(97, 99, 96, 97), (97, 99, 96, 98), (98, 99, 97, 98),
                         (98, 104, 95, 102), (102, 104, 100.6, 102.5), (102.5, 103, 99, 101)])
    line = dict(key='trend:7:v1', support_id='trend:7', kind='trend', time1='2022-01-01', price1=97.,
                time2='2022-01-03', price2=99., known_from='2022-01-03', through='2022-01-06')
    rows = unified_signals.build_timeline(frame, [line])
    for i in (3, 4, 5):
        boundary = 97 + (99 - 97) * i / 2
        assert f'{boundary:,.2f}' in ' '.join(rows[i]['context']['levels'])
    assert frame.iloc[3].low < 100 < frame.iloc[3].close
    assert not by_stage(rows[3], 'long_candidate', 'breakout')
    candidate, = by_stage(rows[4], 'long_candidate', 'breakout')
    assert candidate['reference_price'] == 101 and frame.iloc[4].low <= 101 <= frame.iloc[4].close
    assert frame.iloc[5].close < 102 and any(candidate['id'] in s['related_ids'] for s in by_stage(rows[5], 'invalidated'))


def test_d_maintained_original_and_new_break_each_get_selected_close_volume_and_slope():
    frame = synthetic_frame(DOJI, BOUNCE, HAMMER)
    rows = unified_signals.build_timeline(frame, [dict(horizontal(96.), kind='zone', top=98.)])
    row = rows[6]
    first, = by_stage(row, 'long_candidate')
    assert first['occurred_on'] == rows[5]['date'] and first['status'] == 'maintained'
    assert frame.iloc[5].close < 98 < frame.iloc[6].close
    e = row['context']['explanations']
    assert e['volume']['ratio'] == pytest.approx(80 / ((100 + 100 + 300) / 3))
    assert row['context']['slope_recent'] == pytest.approx(log(102 / 97) / 2)
    for name in ('첫 반응 유지 중인 날', '상향 돌파'):
        assert any(name in note and '0.48배' in note for note in e['cautions'])
        assert any(name in note and '종가 로그 기울기' in note for note in e['evidence'])


def test_d_downward_deceleration_is_still_down_and_missing_volume_cannot_confirm_a_break():
    frame = bottom.bars([(v+1, v+2, v-1, v) for v in (112., 108., 102., 101., 100.)])
    frame['volume'] = [100., 100., 100., 100., float('nan')]
    row = unified_signals.build_timeline(frame)[-1]
    assert log(102 / 112) / 2 < log(100 / 102) / 2 < 0
    detail = row['context']['explanations']
    assert (detail['slope']['direction'], detail['slope']['change']) == ('down', 'slowing')
    assert (detail['volume']['state'], detail['volume']['ratio']) == ('missing', None)
    assert not by_stage(row, 'long_candidate') and not by_stage(row, 'short_candidate')
    frame.loc[4, 'volume'] = 300.
    high = unified_signals.build_timeline(frame)[-1]
    assert high['context']['explanations']['volume']['ratio'] == 3
    assert not by_stage(high, 'long_candidate') and not by_stage(high, 'short_candidate')


@pytest.mark.parametrize('second', [102., 100.])
def test_d_distinct_originals_at_same_stage_show_price_day_or_id(second):
    frame = bottom.bars([(97, 98, 96, 97), (97, 99, 96, 98), (98, 105, 97, 104), (104, 105, 99.5, 103)])
    lines = [horizontal(100.), dict(horizontal(second), key='manual:8:v1', support_id='manual:8')]
    row = unified_signals.build_timeline(frame, lines)[-1]
    assert frame.iloc[2].close > max(100., second)
    assert frame.iloc[3].low <= min(100., second) <= max(100., second) <= frame.iloc[3].close
    candidates = by_stage(row, 'long_candidate', 'breakout')
    assert len(candidates) == 2 and {s['id'] for s in candidates} == set(row['decision']['event_ids'])
    notes = [n for n in row['context']['explanations']['cautions'] if '거래량' in n]
    assert len(notes) == 2
    for s in candidates:
        assert any(f"발생 {row['date']} · 기준 {s['reference_price']:g}" in n
                   and (second != 100 or s['id'] in n) for n in notes)


def test_e_two_independent_levels_really_conflict_and_ending_does_not_reissue():
    frame, versions = opposite_candidates()
    bar = frame.iloc[-1]
    assert bar.low <= 100 <= bar.close < 110 <= bar.high and bar.close < frame.iloc[-2].close
    row = unified_signals.build_timeline(frame, versions)[-1]
    assert row['decision']['stage'] == 'conflict'
    for stage, price in [('long_candidate', 100), ('short_candidate', 110)]:
        event, = by_stage(row, stage, 'breakout')
        assert event['id'] in row['decision']['event_ids'] and event['reference_price'] == price
    extended = bottom.bars(top.LIFECYCLE[:13] + [top.HOLD] * 12)
    rows = unified_signals.build_timeline(extended, [horizontal(100.)])
    candidate, = by_stage(rows[12], 'short_candidate', 'breakout')
    assert candidate['valid_through'] == rows[20]['date']
    assert any(candidate['id'] in s['related_ids'] for s in by_stage(rows[21], 'expired'))
    assert all(not any(candidate['id'] in s['source_ids'] for s in by_stage(r, 'short_candidate')) for r in rows[21:])


def test_e_no_event_unavailable_and_future_drawings_are_distinct():
    frame = bottom.bars([(101, 102, 100, 101)] * 30)
    future = dict(horizontal(101.), known_from='2022-02-01')
    expected = unified_signals.build_timeline(frame)
    assert unified_signals.build_timeline(frame, [future]) == expected
    assert expected[-1]['decision']['stage'] == 'none'
    assert unified_signals.build_timeline(frame, history_available=False)[-1]['decision']['stage'] == 'unknown'
    frame.loc[29, 'high'] = float('nan')
    incomplete = unified_signals.build_timeline(frame)
    assert incomplete[:-1] == expected[:-1]
    assert incomplete[-1]['decision']['stage'] == 'unknown' and incomplete[-1]['warnings']
