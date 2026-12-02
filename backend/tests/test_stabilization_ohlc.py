"""고정 시세 독립 검사가 원본과 어긋난 표시값·봉·기한을 실제로 발견하는지 확인한다."""
from copy import deepcopy
from pathlib import Path

import pytest

from app.services import unified_signals
from test_double_top import HOLD, LIFECYCLE, MANUAL, bars


@pytest.fixture()
def audit(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from research.mvp_stabilization import ohlc_audit
    return ohlc_audit


def test_independent_audit_catches_wrong_price_and_fabricated_or_future_sources(audit):
    frame = bars(LIFECYCLE)
    rows = unified_signals.build_timeline(frame, [MANUAL])
    day = deepcopy(rows[12])
    candidate, = [s for s in day['signals'] if s['stage'] == 'short_candidate']
    assert audit.audit_timeline(frame, [day], [MANUAL])['counts']['failed'] == 0
    candidate['reference_price'] += 1
    candidate['valid_through'] = day['date']
    candidate['source_ids'].append('검사용 가짜 원본')
    result = audit.audit_timeline(frame, [day], [MANUAL])
    assert {f['rule'] for f in result['failures']} == {
        'published_reference_price', 'source_ids_on_issue_date', 'published_candidate_deadline'}
    assert all(f['date'] == day['date'] for f in result['failures'])
    candidate['occurred_on'] = rows[13]['date']
    assert any(f['rule'] == 'source_ids_on_issue_date' for f in audit.audit_timeline(frame, [day], [MANUAL])['failures'])


def test_independent_audit_catches_corrupted_ohlc_and_expiry_against_unchanged_originals(audit, monkeypatch):
    frame = bars(LIFECYCLE[:13] + [HOLD] * 12)
    rows = unified_signals.build_timeline(frame, [MANUAL])
    actual = audit._originals(frame, [MANUAL])
    result = audit.audit_timeline(frame, rows, [MANUAL])
    assert result['counts']['failed'] == 0
    assert result['rules']['neckline_short_retest']['pass'] and result['rules']['drawing_expiry']['pass']
    for records in actual.values():
        for source, kind, _, e, _ in records:
            if source == 'double-top' and kind == 'neckline_retest_short':
                e['valid_through'] = rows[19]['date']
    monkeypatch.setattr(audit, '_originals', lambda *_: actual)
    altered = frame.copy()
    # 이탈일은 넥라인 위에서 마감시키고, 따로 저항을 시험한 날은 고가를 선 아래로 낮춘다.
    altered.loc[9, 'close'] = 100.5
    altered.loc[11, 'high'] = 99.5
    findings = {(f['date'], f['rule']) for f in audit.audit_timeline(altered, rows, [MANUAL])['failures']}
    assert {(rows[9]['date'], 'neckline_close_down'), (rows[12]['date'], 'neckline_short_retest'),
            (rows[21]['date'], 'structure_expiry')} <= findings


def test_conflict_audit_rejects_inactive_side_and_expired_linked_candidate(audit):
    frame = bars(LIFECYCLE[:13] + [HOLD] * 12)
    rows = unified_signals.build_timeline(frame, [MANUAL])
    day = deepcopy(rows[22])
    short, = [s for s in rows[12]['signals'] if s['stage'] == 'short_candidate']
    # PR2에는 같은 ID가 아직 유지되지만 연결된 PR3의 원래 표시 기한은 이미 지났다.
    day['signals'].append(dict(short, status='maintained'))
    fake_long = dict(short, id='기간 내 원본이 없는 롱', direction='long', stage='long_candidate')
    day['signals'].append(fake_long)
    day['decision'] = dict(stage='conflict', event_ids=[short['id'], fake_long['id']])
    result = audit.audit_timeline(frame, [day], [MANUAL])
    failed = {x['rule'] for x in result['failures']}
    assert {'conflict_current_id_long', 'conflict_maintained_candidate_deadline', 'conflict_two_live_sides'} <= failed
    assert result['rules']['conflict_current_id_short'] == {'pass': 1}
