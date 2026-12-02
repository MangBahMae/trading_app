"""관찰용 설정에서 통합 API가 둥근 구조와 당시의 일봉 근거를 실제 선택일에 연결하는지 검사한다."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import dashboard, unified_signals
from rounded_examples import frame_for
from test_chart_structure import MANUAL, bars


@pytest.fixture
def enabled(monkeypatch):
    for name in ('ENABLE_ROUNDED_STRUCTURE', 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', 'ENABLE_UNIFIED_SIGNALS'):
        monkeypatch.setattr(dashboard.feature_flags, name, True)


@pytest.mark.parametrize('pattern,candidate_day', [('rounded_bottom', 19), ('rounded_top', 20)])
def test_selected_day_preserves_original_close_separate_retest_and_future_prefix(enabled, pattern, candidate_day):
    frame = frame_for(pattern)
    version = dict(MANUAL, bottom=111., top=111.) if pattern == 'rounded_bottom' else dict(MANUAL, bottom=109., top=109.)
    rows = unified_signals.build_timeline(frame, (version,))
    for n in range(15, len(frame) + 1):
        assert unified_signals.build_timeline(frame.iloc[:n], (version,)) == rows[:n]
    early = dict(version, key='manual:8:v1', support_id='manual:8', known_from='2022-01-20')
    assert unified_signals.build_timeline(frame, (version, early))[:19] == rows[:19]
    matches = [s for s in rows[candidate_day - 1]['signals'] if s.get('rounded')]
    candidate, = matches
    metadata = candidate['rounded']
    assert len(candidate['sources']) >= 2 and 'breakout' in candidate['sources']
    assert metadata['event_id'] in candidate['source_ids'] and metadata['event_id'] != candidate['id']
    assert metadata['started_on'] == '2022-01-01' and metadata['detected_on'] == '2022-01-17'
    assert metadata['confirmed_on'] == '2022-01-18' and metadata['retest_on'] == '2022-01-19'
    assert metadata['issued_close'] == frame.close.iloc[candidate_day - 1]


def test_api_switches_are_independent(enabled, monkeypatch):
    frame = frame_for('rounded_bottom')
    monkeypatch.setattr(unified_signals.drop, 'closed_daily_through', lambda day, now: frame[frame.open_time.dt.date <= day])
    monkeypatch.setattr(unified_signals.journal, 'load_drawing_versions',
                        lambda as_of: dict(versions=[], status='absent'))
    url = '/api/unified-signals?date=' + date(2022, 1, 19).isoformat()
    with TestClient(app) as client:
        observed = client.get(url).json()
        assert observed['date'] == '2022-01-19' and observed['decision']['stage'] == 'long_candidate'
        assert observed['signals'][0]['rounded']['retest_on'] == observed['date']
        monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', False)
        old_context = client.get(url).json()
        assert old_context['signals'] == observed['signals'] and 'explanations' not in old_context['context']
        monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', False)
        off = client.get(url).json()
        assert not any(s.get('rounded') for s in off['signals'])
        monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', True)
        context_only = client.get(url).json()
        assert context_only['decision'] == off['decision'] and context_only['signals'] == off['signals']
        assert 'explanations' in context_only['context']


def test_existing_daily_candle_rules_supply_evidence_and_need_valid_exhaustion_volume(enabled):
    frame = bars([(100, 106, 99, 105), (105, 105.5, 104, 104.8), (104.8, 108, 104, 107),
                  (107, 108, 101, 102)])
    rows = unified_signals.build_timeline(frame)
    assert any('매물소진 - 매도' in t for t in rows[1]['market']['evidence'])
    assert any('장악형 하락' in t for t in rows[3]['market']['evidence'])
    assert not any(s['stage'].endswith('_candidate') for r in rows for s in r['signals'])
    for value in (0, float('nan')):
        frame.loc[0, 'volume'] = value
        assert not any('매물소진' in t for t in unified_signals.build_timeline(frame)[1]['market']['evidence'])
