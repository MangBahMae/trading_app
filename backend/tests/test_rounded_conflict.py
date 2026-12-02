"""서로 다른 가격의 원본 재시험 후보가 살아 있는 동안 둥근 구조도 대표 판단에 남는지 검증한다."""
import pytest

from app.services import dashboard, unified_signals
from rounded_examples import TAIL, frame_for
from triple_examples import horizontal


@pytest.mark.parametrize('pattern,tail,level,conflict_day', [
    ('rounded_bottom', TAIL[:2] + [(112.4, 113.1, 111.3, 112.), (112., 112.5, 111.5, 112.1),
                                  (112.1, 113.4, 112., 113.)], 112.7, '2022-01-20'),
    # frame_for는 이 가격들을 220−가격으로 반전한다. 실제 수평선은 105.5다.
    ('rounded_top', TAIL[:3] + [(114., 115.6, 112.3, 115.), (115., 115.1, 112.7, 113.),
                                (113., 114.55, 112.8, 113.4), (113.4, 115.5, 113.2, 115.)], 105.5, '2022-01-23'),
])
def test_opposite_pr3_candidate_conflicts_until_its_own_price_boundary_is_lost(
        monkeypatch, pattern, tail, level, conflict_day):
    frame = frame_for(pattern, tail)
    levels = [horizontal(level)]
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', False)
    original = {r['date']: r for r in unified_signals.build_timeline(frame, levels)}
    monkeypatch.setattr(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True)
    rows = unified_signals.build_timeline(frame, levels)
    conflict = next(r for r in rows if r['date'] == conflict_day)
    rounded, = [s for s in conflict['signals'] if pattern in s['sources']]
    opposite, = [s for s in conflict['signals'] if 'breakout' in s['sources'] and s['stage'].endswith('_candidate')]
    assert opposite in original[conflict_day]['signals']
    assert opposite['direction'] != rounded['direction'] and rounded['stage'].endswith('_candidate')
    assert rounded['status'] == 'maintained' and opposite['status'] == 'new'
    assert opposite['reference_price'] == level != rounded['reference_price']
    assert conflict['decision']['stage'] == 'conflict' and conflict['decision']['direction'] == 'neutral'
    assert {opposite['id'], rounded['id']} <= set(conflict['decision']['event_ids'])
    assert set(opposite['source_ids']).isdisjoint(rounded['source_ids'])
    end = rows[-1]
    assert end['decision']['stage'] == rounded['stage'] and end['decision']['event_ids'] == [rounded['id']]
    assert any(s['stage'] == 'invalidated' and opposite['id'] in s['related_ids'] for s in end['signals'])
