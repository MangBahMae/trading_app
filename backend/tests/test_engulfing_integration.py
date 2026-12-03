"""몸통 탐지부터 원본 사건, 대표 판단, 다음 확인 및 선택일 API까지의 계약."""
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import dashboard, unified_signals as unified
from test_breakout_retest_engine import ZONE, bars
from test_rapid_drop_signals import DOJI, synthetic_frame
from unified_examples import opposite_candidates


WATCH = [(105, 106, 102.5, 103), (103, 107, 100, 106)]
RETEST = [(102, 103, 98, 99), (105, 106, 103, 104), (103.5, 108, 101, 106), (106, 109, 105, 108)]
FIELD = 'daily_bullish_engulfing'


@pytest.fixture(autouse=True)
def enable(monkeypatch):
    for name in ('ENABLE_DAILY_BULLISH_ENGULFING', 'ENABLE_DECISION_GUIDANCE', 'ENABLE_UNIFIED_SIGNALS',
                 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS'):
        monkeypatch.setattr(dashboard.feature_flags, name, True)


def test_only_the_contact_changes_the_decision_and_only_for_its_own_day():
    frame = bars([*WATCH, (106, 109, 105, 108)])
    near = dict(ZONE, top=99.99, bottom=98.)
    future = dict(ZONE, known_from='2022-01-03')
    for versions, recorded in [([], False), ([near], True), ([future], True)]:
        row = unified._rows(frame, versions, True, drawings_recorded=recorded)[1]
        pattern = row[FIELD]
        assert pattern['classification'] == 'shape_only' and not pattern['reactions']
        assert pattern['manual_history'] == ('recorded' if recorded else 'unknown')
        assert row['decision']['stage'] == 'none'
    actual = unified.build_timeline(frame, [ZONE])
    signal, = (s for s in actual[1]['signals'] if s.get('bullish_engulfing'))
    assert (signal['stage'], signal['direction'], signal['status']) == ('watch', 'long', 'new')
    assert actual[1][FIELD]['reactions'][0]['linked_event_ids'] == [signal['id']]
    guide, = (s for s in actual[1]['guidance']['events'] if s['event_id'] == signal['id'])
    assert not guide['next_steps'] and guide['availability'] == 'no_followup'
    assert not any(s['id'] == signal['id'] for s in actual[2]['signals'])
    edited = [dict(ZONE, through='2022-01-02'), dict(future, key='manual:7:v2')]
    assert unified.build_timeline(frame, edited)[:2] == actual[:2]
    assert unified.build_timeline(frame.iloc[:2], [ZONE]) == actual[:2]


def test_candidate_source_prices_dates_rules_and_historical_candle_survive(monkeypatch):
    frame = bars(RETEST)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DAILY_BULLISH_ENGULFING', False)
    original = unified.build_timeline(frame, [ZONE])
    assert all(FIELD not in row for row in original)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DAILY_BULLISH_ENGULFING', True)
    guided = unified.build_timeline(frame, [ZONE])
    for i in (2, 3):
        row = guided[i]
        candidate, = (s for s in row['signals'] if s['stage'] == 'long_candidate')
        old, = (s for s in original[i]['signals'] if s['stage'] == 'long_candidate')
        assert {k: v for k, v in candidate.items() if k != 'bullish_engulfing'} == old
        assert row['guidance'] == original[i]['guidance'] and row['decision'] == original[i]['decision']
        evidence, = candidate['bullish_engulfing']
        assert evidence['shape']['occurred_on'] == '2022-01-03'
        reaction, = evidence['reactions']
        assert reaction['linked_event_ids'] == [candidate['id']] and reaction['version_id'] == ZONE['key']
    assert guided[2][FIELD]['classification'] == 'candidate_evidence'
    assert guided[3][FIELD]['classification'] is None
    assert unified._rows(frame, [ZONE], True, last_only=True) == [guided[-1]]


def test_shape_does_not_remove_drop_risk_or_an_independent_short(monkeypatch):
    drop_frame = synthetic_frame((96., 104., 96., 103., 100))
    drop_day = unified.build_timeline(drop_frame, [dict(ZONE, bottom=96., top=98.)])[-1]
    assert drop_day[FIELD]['classification'] == 'support_watch'
    assert any('급락' in text for text in drop_day['cautions'])
    frame, levels = opposite_candidates()
    frame = pd.concat([frame, bars([(103.5, 108, 100, 107)]).assign(
        open_time=pd.Timestamp('2022-01-06', tz='UTC'))], ignore_index=True)
    original = unified.build_timeline(frame, levels)[-1]
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DAILY_BULLISH_ENGULFING', False)
    old = unified.build_timeline(frame, levels)[-1]
    assert original[FIELD]['shape']['status'] == 'detected' and original[FIELD]['reactions']
    shorts = lambda row: [s for s in row['signals'] if s['direction'] == 'short']
    assert shorts(original) == shorts(old) and shorts(old)
    assert set(old['cautions']) <= set(original['cautions'])
    assert original['decision']['stage'] == 'conflict' and original['guidance']['conflict']


def test_api_distinguishes_history_failure_and_unknown_volume(monkeypatch):
    frame = bars(WATCH).assign(volume=float('nan'))
    monkeypatch.setattr(unified.drop, 'closed_daily_through', lambda *args: frame)
    def broken(**kwargs):
        raise OSError('fixture')
    monkeypatch.setattr(unified.journal, 'load_drawing_versions', broken)
    row = TestClient(app).get('/api/unified-signals?date=2022-01-02').json()
    assert row['decision']['stage'] == 'unknown' and row[FIELD]['manual_history'] == 'unknown'
    assert row[FIELD]['position_status'] == 'unavailable'
    assert row[FIELD]['shape']['status'] == 'detected' and row[FIELD]['shape']['current']['volume'] is None
    monkeypatch.setattr(unified.journal, 'load_drawing_versions', lambda **kw: dict(
        status='recorded', recording_started_at='2021-12-01T00:00:00Z', versions=[], unsupported_line_ids=['old']))
    assert unified.response_for_date(date(2022, 1, 2))[FIELD]['manual_history'] == 'partial'


def test_one_touch_shared_by_two_neutral_sources_becomes_one_long_watch():
    frame = synthetic_frame(DOJI, (97.8, 98, 96, 97, 100), (96.9, 98., 92, 97.9, 100))
    row = unified.build_timeline(frame, [dict(ZONE, bottom=96., top=98.)])[-1]
    reaction, = row[FIELD]['reactions']
    linked = [s for s in row['signals'] if s['id'] in reaction['linked_event_ids']]
    assert len(linked) == 2 and all(s['bullish_engulfing'] for s in linked)
    assert sorted(s['direction'] for s in linked) == ['long', 'neutral']


def test_gap_withholds_location_and_only_valid_consecutive_pairs_supply_a_shape():
    frame = bars([(100, 101, 99, 100), *WATCH])
    frame.loc[1:, 'open_time'] += pd.Timedelta(days=1)
    rows = unified.build_timeline(frame, [ZONE])
    assert rows[1][FIELD]['shape']['reason'] == 'nonconsecutive_days'
    assert rows[2]['decision']['stage'] == 'unknown'
    assert rows[2][FIELD]['shape']['status'] == 'detected' and not rows[2][FIELD]['reactions']
    assert rows[2][FIELD]['manual_history'] == 'recorded' and rows[2][FIELD]['position_status'] == 'unavailable'


def test_incomplete_support_metadata_preserves_original_candidate_and_shape(monkeypatch):
    frame = bars(RETEST[:3])
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DAILY_BULLISH_ENGULFING', False)
    original = unified.build_timeline(frame, [ZONE])[-1]
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DAILY_BULLISH_ENGULFING', True)
    def missing(*args, **kwargs):
        raise KeyError('incomplete support metadata')
    monkeypatch.setattr(unified.engulfing_support, 'reactions', missing)
    row = unified.build_timeline(frame, [ZONE])[-1]
    pattern = row.pop(FIELD)
    assert row == original and row['decision']['stage'] == 'long_candidate'
    assert pattern['shape']['status'] == 'detected' and pattern['position_status'] == 'unavailable'
