"""보조 근거가 가격 후보를 만들거나 거래량 결측이 가짜 자동 기준을 만드는 회귀를 막는다."""
import pandas as pd

from app.services import dashboard, rise_response, unified_signals
from test_chart_structure import BREAK, RETEST, SETUP, bars
from test_rapid_drop_signals import RED, synthetic_frame
from triple_examples import horizontal


def test_bullish_ema_is_explanation_only_and_matches_existing_market_state():
    prices = [100 + i / 10 for i in range(205)]
    frame = bars([(p, p + 0.3, p - 0.3, p) for p in prices])
    row = unified_signals.build_timeline(frame)[-1]
    original = dashboard.pipeline.ma_regime.compute_ma_regime(frame)
    previous = dashboard.market_state.compute_market_state(original).iloc[-1]
    assert previous['state'] == '상승' and '기존 시장 상태 · 상승' in row['market']['evidence']
    for ema in row['context']['ema']:
        assert ema['value'] == original.iloc[-1][f"EMA{ema['period']}"]
        assert (ema['direction'], ema['position']) == ('up', 'above')
    assert not any(s['stage'].endswith('_candidate') for s in row['signals'])
    assert row['context']['slope_recent'] > 0 and row['context']['volume_ratio'] == 1


def test_only_observed_shapes_are_positioned_at_the_selected_close():
    frame = bars([(100, 101, 99, 100)] * 5)
    zone = dict(horizontal(98), top=99, kind='zone')
    trend = dict(key='manual:8:v1', support_id='manual:8', kind='trend', time1='2022-01-01', price1=104,
                 time2='2022-01-03', price2=102, known_from='2022-01-03', through='2022-02-01')
    rows = unified_signals.build_timeline(frame, [zone, trend])
    assert not any(trend['key'] in line for line in rows[1]['context']['levels'])
    assert any('추세선' in line and '(100.00)' in line and '당일 봉 접촉' in line for line in rows[4]['context']['levels'])
    assert any('존' in line and '종가가 위' in line and '지지 반응' in line for line in rows[4]['context']['levels'])
    assert any('캔들 판정' in line and '당시 존 접촉' in line for line in rows[4]['market']['evidence'])


def test_missing_denominator_cannot_create_a_volume_anchor_or_later_retest():
    frame = synthetic_frame(RED, (91, 96, 90.5, 95, 100), (91, 92, 90, 91, 90))
    # 원본 엔진에서 3봉 평균이 확보되면 자동 기준과 재시험 후보가 모두 발행되는 경로.
    original = unified_signals.build_timeline(frame)
    assert any(s['stage'] == 'long_candidate' and 'rapid_drop' in s['sources'] for s in original[-1]['signals'])
    frame.loc[3, 'volume'] = float('nan')
    rows = unified_signals.build_timeline(frame)
    assert rows[5]['context']['volume_ratio'] is None
    assert not any(s['stage'] == 'long_candidate' and 'rapid_drop' in s['sources'] for s in rows[-1]['signals'])


def test_gap_keeps_previous_dates_and_defers_later_decisions():
    frame = synthetic_frame(RED)
    original = unified_signals.build_timeline(frame.iloc[:4])
    frame.loc[4:, ['open_time', 'close_time']] += pd.Timedelta(days=1)
    rows = unified_signals.build_timeline(frame)
    assert rows[:4] == original
    assert all(row['decision']['stage'] == 'unknown' and row['warnings'] for row in rows[4:])


def test_unrecorded_drawings_allow_price_retest_but_failed_source_defers_it(monkeypatch):
    frame = bars(SETUP + [BREAK, RETEST])
    day = frame.open_time.iloc[-1].date()
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_UNIFIED_SIGNALS', True)
    monkeypatch.setattr(unified_signals.drop, 'closed_daily_through', lambda *args: frame)
    monkeypatch.setattr(unified_signals.journal, 'load_drawing_versions',
                        lambda **kwargs: dict(status='unconfirmed', versions=[]))
    ready = unified_signals.response_for_date(day)
    assert ready['decision']['stage'] == 'long_candidate' and ready['warnings']

    def unavailable(*args):
        raise RuntimeError('상승 대응 원본을 조회할 수 없습니다.')

    monkeypatch.setattr(rise_response, 'build_timeline', unavailable)
    failed = unified_signals.response_for_date(day)
    assert failed['decision']['stage'] == 'unknown' and not failed['signals'] and failed['warnings']
