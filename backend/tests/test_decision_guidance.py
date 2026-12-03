"""안내 ON/OFF와 선택일 경계를 기존 엔진의 실제 발행 사건에 대조한다."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import dashboard, unified_signals as unified
from app.services.unified_guidance import _conflict
from rounded_examples import frame_for as rounded_frame
from test_breakout_retest_engine import BASE, TREND, ZONE, bars, run
from unified_examples import opposite_candidates


def entries(row, source='breakout'):
    return [item for item in row['guidance']['events'] if item['source'] == source]


@pytest.mark.parametrize('case', ['opposite', 'rounded_bottom', 'rounded_top'])
def test_guidance_only_adds_one_field_and_preserves_prefixes(monkeypatch, case):
    if case == 'opposite':
        frame, levels = opposite_candidates()
    else:
        frame, levels = rounded_frame(case), []
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', False)
    original = unified.build_timeline(frame, levels)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    guided = unified.build_timeline(frame, levels)
    assert all('guidance' not in old for old in original)
    for old, new in zip(original, guided, strict=True):
        assert {k: v for k, v in new.items() if k != 'guidance'} == old
        guide = new['guidance']
        assert guide['date'] == old['date']
        by_id = {s['id']: s for s in old['signals']}
        for detail in guide['events']:
            event = by_id[detail['event_id']]
            assert detail['source_id'] in event['source_ids'] and detail['source'] in event['sources']
            assert detail['stage'] == event['stage'] and detail['reason'] and detail['summary']
            if detail['status'] == 'ended':
                assert detail['availability'] == 'ended' and not detail['next_steps'] and not detail['exits']
        if old['decision']['stage'] == 'unknown':
            assert not guide['events'] and guide['conflict'] is None
    for end in ([2, 4] if case == 'opposite' else [17, 18, 19, 20]):
        assert unified.build_timeline(frame.iloc[:end], levels)[-1] == guided[end - 1]
    if case == 'opposite':
        assert guided[-1]['guidance']['conflict']['kind'] == 'candidate_candidate'
        side = [entry for entry in entries(guided[-1]) if entry['stage'].endswith('_candidate')]
        assert {s['direction'] for s in side} == {'long', 'short'}
        short, = (s for s in side if s['direction'] == 'short')
        linked = [s for s in guided[-1]['guidance']['events'] if s['event_id'] == short['event_id']]
        assert {s['source'] for s in linked} >= {'rise', 'breakout'}
        assert any(rule['through'] for rule in short['exits'])
        assert not any(rule['through'] for s in linked if s['source'] == 'rise' for rule in s['exits'])


@pytest.mark.parametrize(('long_stage', 'short_stage', 'kind'), [
    ('long_candidate', 'watch', 'candidate_evidence'), ('structure', 'short_candidate', 'candidate_evidence'),
    ('watch', 'structure', 'evidence_evidence'),
])
def test_conflict_uses_only_original_active_contributors(long_stage, short_stage, kind):
    decision = dict(stage='conflict', event_ids=['L', 'S'])
    signals = [dict(id='L', stage=long_stage, direction='long', status='maintained'),
               dict(id='S', stage=short_stage, direction='short', status='new'),
               dict(id='unrelated', stage='long_candidate', direction='long', status='new')]
    assert _conflict(decision, signals)['kind'] == kind
    assert _conflict(dict(stage='long_exit', event_ids=['L']), signals) is None


@pytest.mark.parametrize(('closing', 'eligible'), [(101.99, False), (102., True), (102.01, True)])
def test_breakout_retest_conjunction_matches_closing_price(monkeypatch, closing, eligible):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    rows = unified.build_timeline(bars(BASE + [(103, 104, 101, closing)]), [ZONE])
    watch, = (s for s in entries(rows[1]) if s['stage'] == 'watch')
    step, = (s for s in watch['next_steps'] if s['stage'] == 'long_candidate')
    assert [(c['field'], c['op'], c['value']) for c in step['conditions']] == [
        ('low', 'lte', 102.), ('high', 'gte', 100.), ('close', 'gte', 102.)]
    assert step['through'] == '2022-01-10' and '별도 봉' in step['sequence']
    assert any(s['stage'] == 'long_candidate' for s in entries(rows[2])) == eligible


def test_wait_deadline_then_expiry_has_no_active_condition(monkeypatch):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    rows = unified.build_timeline(bars(BASE + [(105, 106, 104, 105)] * 9), [ZONE])
    final_watch, = entries(rows[-2])
    assert not final_watch['next_steps'] and any(t['through'] == rows[-2]['date'] for t in final_watch['exits'])
    ended, = entries(rows[-1])
    assert ended['stage'] == 'expired' and ended['availability'] == 'ended'
    assert not ended['next_steps'] and not ended['exits']
    last_allowed = unified.build_timeline(bars(BASE + [(105, 106, 104, 105)] * 7 + [(103, 104, 101, 102)]), [ZONE])
    assert any(s['stage'] == 'long_candidate' for s in entries(last_allowed[-1]))


def test_trendline_uses_the_selected_day_projection(monkeypatch):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    frame = bars([(101, 103, 100, 102), (102, 104, 101, 102), (102, 106, 101, 105), (106, 108, 105, 106)])
    rows = unified.build_timeline(frame, [TREND])
    for row, value in zip(rows[-2:], (103., 102.), strict=True):
        watch, = (e for e in entries(row) if e['stage'] == 'watch' and e['next_steps'])
        rule, = watch['next_steps']
        assert all(c['value'] == value and c['dynamic'] for c in rule['conditions'])


def test_declared_zone_end_caps_wait_but_future_edits_do_not(monkeypatch):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    frame = bars(BASE + [(105, 106, 104, 105)] * 3)
    zone = dict(ZONE, end='2022-01-04', through='2022-01-04')
    rows = unified.build_timeline(frame, [zone])
    assert entries(rows[1])[0]['next_steps'][0]['through'] == zone['end']
    assert not entries(rows[3])[0]['next_steps']
    assert entries(rows[4])[0]['status'] == 'ended'
    # 미래 편집으로 실제 through만 하루 빨라져도 이전 마감의 안내가 변하면 안 된다.
    earlier = unified.build_timeline(frame, [dict(zone, through='2022-01-03', end_reason='replaced')])
    assert earlier[:3] == rows[:3]


@pytest.mark.parametrize(('closing', 'stage'), [(98.99, 'short_candidate'), (99., 'watch'), (102., 'watch')])
def test_short_touch_same_bar_needs_both_closes_and_recovery_takes_precedence(monkeypatch, closing, stage):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    frame = bars([(104, 105, 103, 104), (104, 105, 98, 99), (99, 103, 97, closing)])
    rows = unified.build_timeline(frame, [ZONE])
    attempt, = (s for s in entries(rows[1]) if s['stage'] == 'watch')
    touch, reject = attempt['next_steps']
    assert touch['stage'] == 'retest_touch' and reject['stage'] == 'short_candidate'
    assert [(c['field'], c['op']) for c in touch['conditions'] if c['field']] == [
        ('previous_close', 'lt'), ('open', 'lte'), ('high', 'gte')]
    assert [(c['field'], c['op'], c['value']) for c in reject['conditions'] if c['field']] == [
        ('close', 'lt', 100.), ('close', 'lt', 99.)]
    active = entries(rows[-1])
    assert any(s['stage'] == stage for s in active)
    assert any(s['stage'] == 'short_candidate' for s in active) == (closing < 99.)
    if closing == 102.:
        assert any(t['stage'] == 'long_candidate' for s in active for t in s['next_steps'])


@pytest.mark.parametrize(('low', 'observed'), [(102., 'long_candidate'), (102.01, 'returned_above')])
def test_zone_inside_caution_and_gap_recovery_match_source(monkeypatch, low, observed):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    frame = bars(BASE + [(103, 104, 99, 100), (103, 104, low, 103)])
    source = run(frame, ZONE)
    rows = unified.build_timeline(frame, [ZONE])
    opening = next(e for e in entries(rows[1]) if e['source_id'] == source[1]['active'][0]['id'])
    caution, = [s for s in opening['next_steps'] if s['stage'] == 'watch']
    assert [(c['field'], c['op'], c['value']) for c in caution['conditions']] == [
        ('close', 'gte', 100.), ('close', 'lt', 102.)]
    assert source[2]['active'][0]['type'] == 'breakout_caution'
    inside = next(e for e in entries(rows[2]) if e['source_id'] == source[2]['active'][0]['id'])
    restore, = [s for s in inside['next_steps'] if s['stage'] == 'watch']
    assert [(c['field'], c['op'], c['value']) for c in restore['conditions']] == [
        ('low', 'gt', 102.), ('close', 'gte', 102.)]
    assert source[3]['active'][0]['type'] == observed


@pytest.mark.parametrize(('close', 'expected'), [(101.99, False), (102., True), (102.01, True)])
def test_zone_caution_can_clear_while_long_candidate_remains(monkeypatch, close, expected):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    frame = bars(BASE + [(103, 104, 101, 103), (103, 103, 100, 101), (101, 104, 101, close)])
    source = run(frame, ZONE)
    original = {e['type']: e['id'] for e in source[-2]['active']}
    candidate, caution = original['long_candidate'], original['breakout_caution']
    row = unified.build_timeline(frame, [ZONE])[-2]
    by_source = {e['source_id']: e for e in row['guidance']['events'] if e['source'] == 'breakout'}
    recovery, = by_source[caution]['next_steps']
    assert recovery['stage'] == 'watch'
    rule, = recovery['conditions']
    assert (rule['field'], rule['op'], rule['value']) == ('close', 'gte', 102.)
    assert (close >= rule['value']) == expected
    assert not by_source[candidate]['next_steps']
    assert any(e['id'] == candidate and e['status'] == 'maintained' for e in source[-1]['active'])
    assert any(e['type'] == 'returned_above' for e in source[-1]['events']) == expected
    assert any(e['id'] == caution for e in source[-1]['active']) != expected


@pytest.mark.parametrize('has_candidate', [False, True])
@pytest.mark.parametrize('version_reason', ['replaced', 'ended'])
def test_version_end_on_final_bar_precedes_timeout_and_price(monkeypatch, has_candidate, version_reason):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    prefix = BASE + ([(103, 104, 101, 103)] if has_candidate else [])
    frame = bars(prefix + [(105, 106, 104, 105)] * 8 + [(105, 106, 95, 96)])
    end = frame.iloc[-2].open_time.date().isoformat()
    zone = dict(ZONE, end=end, through=end, end_reason=version_reason)
    source = run(frame, zone)
    rows = unified.build_timeline(frame, [zone])
    active = next(e for e in entries(rows[-2]) if e['source_id'] == source[-2]['active'][0]['id'])
    assert not active['next_steps'] and len(active['exits']) == 2
    replacement, termination = active['exits']
    assert replacement['stage'] == 'invalidated'
    assert termination['stage'] == ('invalidated' if has_candidate else 'expired')
    assert all(t['through'] == end for t in active['exits'])
    event, = source[-1]['events']
    assert event['type'] == ('version_replaced' if version_reason == 'replaced' else 'version_ended')
    ended = next(e for e in entries(rows[-1]) if e['source_id'] == event['id'])
    assert ended['stage'] == (replacement if version_reason == 'replaced' else termination)['stage']


def test_api_withholds_only_missing_source_guidance(monkeypatch):
    from app.services import guidance_breakout
    frame, levels = opposite_candidates()
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_UNIFIED_SIGNALS', True)
    monkeypatch.setattr(unified.drop, 'closed_daily_through', lambda *args: frame.copy())
    monkeypatch.setattr(unified.journal, 'load_drawing_versions', lambda **kw: dict(
        versions=levels, status='recorded', recording_started_at='2022-01-01T00:00:00Z'))
    url = '/api/unified-signals?date=' + frame.open_time.iloc[-1].date().isoformat()
    client = TestClient(app)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', False)
    old = client.get(url).json()
    assert old['decision']['stage'] == 'conflict' and 'guidance' not in old
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    def missing_input(*args):
        raise KeyError('incomplete source data')
    monkeypatch.setattr(guidance_breakout, 'describe', missing_input)
    response = client.get(url)
    assert response.status_code == 200
    new = response.json()
    guidance = new.pop('guidance')
    assert new == old
    assert all(s['availability'] == 'insufficient' and not s['next_steps']
               for s in guidance['events'] if s['source'] == 'breakout')
    assert any(s['source'] == 'rise' and s['exits'] for s in guidance['events'])


def test_guidance_reason_identifies_retest_that_issued_rounded_candidate(monkeypatch):
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    row = unified.build_timeline(rounded_frame('rounded_top').iloc[:20])[-1]
    event, = (s for s in row['signals'] if s['stage'] == 'short_candidate' and 'rounded_top' in s['sources'])
    item, = (s for s in entries(row, 'rounded_top') if s['source_id'] == event['id'])
    assert event['retest_on'] == '2022-01-19' and event['occurred_on'] == '2022-01-20'
    assert event['label'] in item['reason'] and '재시험일 2022-01-19' in item['reason']


def test_shared_release_keeps_source_prices_and_separate_candidate_boundaries(monkeypatch):
    import test_double_top as top
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_DECISION_GUIDANCE', True)
    release_frame = top.bars(top.SETUP + [(108.5, 110.3, 106, 109.5), top.PEAK_FAIL, (103, 112, 102, 112)])
    ended = unified.build_timeline(release_frame)[-1]
    event, = (s for s in ended['signals'] if s['stage'] == 'invalidated' and 'double_top' in s['sources'])
    guides = {s['source']: s for s in ended['guidance']['events'] if s['event_id'] == event['id']}
    assert event['reference_price'] == guides['rise']['reference_price'] == pytest.approx(111.1)
    assert guides['double_top']['reference_price'] == 110.
    assert all(s['status'] == 'ended' and not s['next_steps'] for s in guides.values())

    row = unified.build_timeline(top.bars(top.LIFECYCLE[:13]), [dict(top.MANUAL, kind='zone', top=101.)])[-1]
    event, = (s for s in row['signals'] if s['stage'] == 'short_candidate' and 'double_top' in s['sources'])
    guides = {s['source']: s for s in row['guidance']['events'] if s['event_id'] == event['id']}
    assert guides['breakout']['source_id'] == guides['rise']['source_id']
    assert guides['breakout']['invalidation'] == guides['rise']['invalidation'] == '종가 101 이상'
    assert guides['double_top']['invalidation'] == '종가 100 이상'
