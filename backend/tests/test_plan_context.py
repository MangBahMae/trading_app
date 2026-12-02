"""관찰 설명은 원본 판단을 보존하고, 선택한 마감봉까지의 측정 가능한 근거만 사용한다."""
from math import log
from types import SimpleNamespace

import pytest

from app.services import dashboard, plan_context, unified_signals
from app.services.signal_types import Signal
from rounded_examples import frame_for as rounded_frame
from test_chart_structure import bars
from triple_examples import frame_for, horizontal
from unified_examples import opposite_candidates


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', True)


@pytest.mark.parametrize('volumes,state,mean,ratio', [
    ([30, 60, 90, 120], 'high', 60, 2),
    ([30, 60, 90, 72], 'above_average', 60, 1.2),
    ([30, 60, 90, 60], 'average', 60, 1),
    ([30, 60, 90, 24], 'low', 60, .4),
    ([30, 60, 90, 0], 'zero', 60, 0),
    ([0, 0, 0, 24], 'zero_baseline', 0, None),
    ([30, 60, 90, float('nan')], 'missing', 60, None),
    ([30, float('nan'), 90, 24], 'missing', None, None),
    ([30, 24], 'insufficient_history', None, None),
])
def test_volume_uses_only_prior_bars_and_separates_unknowns(enabled, volumes, state, mean, ratio):
    frame = bars([(100, 101, 99, 100)] * len(volumes))
    frame['volume'] = volumes
    row = unified_signals.build_timeline(frame)[-1]
    v = row['context']['explanations']['volume']
    assert (v['state'], v['prior_mean'], v['ratio'], v['lookback']) == (state, mean, ratio, 3)
    assert v['ratio'] == row['context']['volume_ratio']
    assert (v['current'] is None) == (volumes[-1] != volumes[-1])


@pytest.mark.parametrize('recent,prior,direction,change', [
    (.04, .02, 'up', 'accelerating'), (-.04, -.02, 'down', 'accelerating'),
    (.01, .02, 'up', 'slowing'), (-.01, -.02, 'down', 'slowing'),
    (.01, .01, 'up', 'steady'), (0, .01, 'flat', 'flat'), (0, 0, 'flat', 'flat'),
    (-.01, .02, 'down', 'reversed'), (.01, -.02, 'up', 'reversed'),
    (.02, 0, 'up', 'started'), (.02, None, 'up', 'unknown'), (None, None, 'unknown', 'unknown'),
])
def test_slope_change_has_a_direction_only_with_observed_data(recent, prior, direction, change):
    info = plan_context.describe_slope(dict(slope_recent=recent, slope_previous=prior))
    assert (info['direction'], info['change']) == (direction, change)


def test_contextual_volume_slope_conflict_and_price_distances(enabled):
    frame, drawings = opposite_candidates()
    frame.loc[4, 'volume'] = 33.
    row = unified_signals.build_timeline(frame, drawings)[4]
    assert row['decision']['stage'] == 'conflict'
    e = row['context']['explanations']
    assert (e['resistance']['price'], e['support']['price']) == (110, 100)
    assert e['resistance']['source_id'] == drawings[1]['key'] and e['support']['source_id'] == drawings[0]['key']
    assert e['resistance']['distance'] == 6 and e['support']['distance_pct'] == pytest.approx(100 * 4 / 104)
    assert e['slope']['change'] == 'reversed' and row['context']['slope_recent'] == pytest.approx(log(104 / 99) / 2)
    assert any('지지 재시험' in line and '0.33배' in line for line in e['cautions'])
    assert any('저항 재시험' in line and '0.33배' in line for line in e['cautions'])
    assert any('저항 재시험' in line and '상승 전환' in line for line in e['cautions'])


def test_zone_edges_and_projected_trend_both_use_selected_close(enabled):
    frame = bars([(100, 101, 99, 100)] * 5)
    zone = dict(horizontal(97), kind='zone', top=103)
    version = dict(key='manual:8:v1', support_id='manual:8', kind='trend', time1='2022-01-01',
                   price1=106, time2='2022-01-03', price2=104, known_from='2022-01-03', through='2022-02-01')
    rows = unified_signals.build_timeline(frame, [zone, version])
    early, late = [rows[i]['context']['explanations'] for i in (1, 4)]
    assert early['resistance']['price'] == 103 and late['support']['price'] == 97
    assert late['resistance']['source_id'] == version['key'] and late['resistance']['price'] == 102


def test_high_volume_fall_agrees_with_short_retest_and_opposes_long_retest(enabled):
    frame, versions = opposite_candidates()
    frame.loc[4, 'volume'] = 300.
    explanation = unified_signals.build_timeline(frame, versions)[4]['context']['explanations']
    assert any('저항 재시험 · 전일 대비 종가 하락' in s and '3.00배' in s for s in explanation['evidence'])
    assert any('지지 재시험 · 전일 대비 종가 하락' in s and '3.00배' in s for s in explanation['cautions'])


@pytest.mark.parametrize('multiplier', [1.01, .96])
def test_constant_compounding_has_no_conflicting_acceleration_labels(enabled, multiplier):
    frame = bars([tuple(price * multiplier**i for price in (100., 101., 99., 100.)) for i in range(14)])
    for row in unified_signals.build_timeline(frame)[4:]:
        assert row['context']['explanations']['slope']['change'] == 'steady'
        assert not any('종가 기울기' in s for s in row['market']['evidence'])
        assert '하락 둔화' not in row['market']['label'] and '하락 가속' not in row['market']['label']


@pytest.mark.parametrize('pattern,side,caution', [
    ('rounded_bottom', 'long', '넥라인 종가 돌파 전'), ('rounded_top', 'short', '넥라인 종가 이탈 전'),
])
def test_rounded_watch_discloses_uncrossed_neckline(enabled, monkeypatch, pattern, side, caution):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    watch, crossing = unified_signals.build_timeline(rounded_frame(pattern))[16:18]
    assert (watch['decision']['stage'], watch['decision']['direction']) == ('watch', side)
    assert caution in watch['cautions']
    assert crossing['decision']['stage'] == 'structure' and caution not in crossing['cautions']


def test_opposing_ema_and_real_candles_and_structure_barriers_remain_evidence():
    day = '2022-01-04'
    candle = SimpleNamespace(close=100, volume=30)
    context = dict(volume_bars=3, volume_ratio=1., slope_recent=.02, slope_previous=.01,
                   ema=[dict(period=20, direction='up', position='above'),
                        dict(period=200, direction='down', position='below')])
    structure = dict(status='new', id='double-bottom:original', structure_id='double-bottom:example',
                     first_low={'price':95}, neckline={'price':104})
    signal = dict(id='candidate:original', source_ids=['candidate:original'], stage='long_candidate',
                  direction='long', occurred_on=day, retest_on=day, status='new', label='롱 후보', reference_price=99)
    before = dict(signal)
    e = plan_context.explain(bars=[candle] * 4, context=context, versions=[], structures=[structure],
        decision=dict(event_ids=[signal['id']]), signals=[signal], breakout=dict(events=[], active=[]),
        rise=dict(date=day, details=dict(market={'swing_highs': [], 'swing_lows': []})), volume_multiple=2,
        candles=[Signal('망치형', 'long', near_zone=True), Signal('매물소진', 'short'), Signal('도지 참고', 'reference')])
    assert e['support']['source_id'] == signal['id'] and e['resistance']['source_id'] == structure['id']
    assert any('EMA200 하락' in line for line in e['cautions'])
    assert any('EMA20 상승' in line for line in e['evidence'])
    assert any('반대 방향' in line and '매물소진' in line for line in e['cautions'])
    assert any('망치형' in line and '존 접촉' in line for line in e['evidence'])
    assert not any('도지 참고' in line for line in (*e['evidence'], *e['cautions']))
    assert signal == before


def test_off_and_on_share_decisions_and_event_ids_and_future_inputs_leave_past_intact(monkeypatch):
    frame = frame_for('triple_bottom')
    frame['volume'] = [25., 0., 80., 10.] * 5
    versions = [horizontal(113)]
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', False)
    prior = unified_signals.build_timeline(frame, versions)
    assert all('explanations' not in row['context'] for row in prior)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', True)
    actual = unified_signals.build_timeline(frame, versions)
    assert [(r['decision'], r['signals']) for r in actual] == [(r['decision'], r['signals']) for r in prior]
    future = dict(horizontal(101), key='manual:late:v1', support_id='manual:late', known_from='2022-02-01')
    for stop in (1, 8, 13, 16, 17, len(frame)):
        prefix = unified_signals.build_timeline(frame.iloc[:stop], [*versions, future])
        assert prefix == actual[:stop]
