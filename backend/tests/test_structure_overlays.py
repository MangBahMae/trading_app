"""기존 구조 엔진의 합성 마감봉을 통합 API와 차트 좌표에서 대조한다."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import chart_structure, dashboard, double_top, rounded_structure, triple_structure, unified_signals
from app.services.structure_overlays import _annotation_curves
import rounded_examples
import test_chart_structure as bottom
import test_double_top as top
import triple_examples


@pytest.fixture
def flags(monkeypatch):
    for name in ('ENABLE_UNIFIED_SIGNALS', 'ENABLE_ROUNDED_STRUCTURE', 'ENABLE_STRUCTURE_OVERLAYS',
                 'ENABLE_DECISION_GUIDANCE', 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', 'ENABLE_DAILY_BULLISH_ENGULFING'):
        monkeypatch.setattr(dashboard.feature_flags, name, True)
    return dashboard.feature_flags


def pattern_case(pattern):
    if pattern == 'double_bottom':
        return bottom.bars(bottom.SETUP + [bottom.BREAK, bottom.RETEST, bottom.ABOVE, bottom.LOSS]), chart_structure
    if pattern == 'double_top':
        return bottom.bars(top.LIFECYCLE), double_top
    if pattern.startswith('triple_'):
        return triple_examples.frame_for(pattern), triple_structure
    return rounded_examples.frame_for(pattern), rounded_structure


@pytest.mark.parametrize('pattern', ('double_bottom', 'double_top', 'triple_bottom', 'triple_top',
                                     'rounded_bottom', 'rounded_top'))
def test_overlay_tracks_original_points_dates_and_lifecycle(flags, monkeypatch, pattern):
    frame, engine = pattern_case(pattern)
    closes = dict(zip(frame.open_time.dt.strftime('%Y-%m-%d'), frame.close, strict=True))
    raw_rows = engine.build_timeline(frame)
    on = unified_signals.build_timeline(frame)
    stages = set()
    for raw, row in zip(raw_rows, on, strict=True):
        items = [o for o in row['structure_overlays'] if o['pattern'] == pattern]
        src = (raw['signal'] if 'signal' in raw else
               next((s for s in raw['signals'] if s['pattern'] == pattern), None))
        if not src:
            assert items == []
            continue
        overlay, = items
        panel, = [s for s in row['signals'] if s['id'] == overlay['event_id']]
        assert overlay['source_event_id'] == src['id'] and src['id'] in panel['source_ids']
        assert overlay['structure_id'] == src['structure_id']
        assert overlay['representative'] == (panel['id'] in row['decision']['event_ids'])
        assert overlay['stage'] == ('candidate' if panel['stage'].endswith('_candidate') else panel['stage'])
        assert overlay['direction'] == ('long' if pattern.endswith('_bottom') else 'short')
        assert overlay['occurred_on'] == src['occurred_on']
        assert overlay['active'] == (src['status'] != 'ended')
        stages.add(overlay['stage'])
        if pattern.startswith('rounded_'):
            points = [(day, close) for day, close in closes.items() if src['formation_start'] <= day <= src['detected_on']]
            assert len(points) == 17
        elif pattern.startswith('triple_'):
            points = sorted((p['date'], p['price']) for p in [*src['tests'], *src['turns']])
        else:
            key = 'low' if pattern.endswith('bottom') else 'high'
            points = [(src[k]['date'], src[k]['price']) for k in ('first_' + key, 'neckline', 'retry_' + key)]
        assert overlay['body'] == [dict(date=d, price=p) for d, p in points]
        assert points[-1][0] <= row['date']
        assert overlay['neckline'] == src['neckline']
        confirmed = src.get('breakout_on') or src.get('breakdown_on')
        assert overlay['confirmed'] == (dict(date=confirmed, price=closes[confirmed]) if confirmed else None)
        retest = src.get('retest_on')
        if pattern == 'double_bottom' and overlay['stage'] in ('candidate', 'invalidated'):
            retest = '2022-01-10'
        assert overlay['retest'] == (dict(date=retest, price=src['neckline']['price']) if retest else None)
        if retest and pattern.endswith('top') and overlay['stage'] == 'candidate':
            assert retest < overlay['occurred_on']
    assert stages == {'watch', 'structure', 'candidate', 'invalidated'}
    assert unified_signals.build_timeline(frame.iloc[:-3]) == on[:-3]
    monkeypatch.setattr(flags, 'ENABLE_STRUCTURE_OVERLAYS', False)
    off = unified_signals.build_timeline(frame)
    assert [{k: v for k, v in r.items() if k != 'structure_overlays'} for r in on] == off


@pytest.mark.parametrize('pattern', ('triple_bottom', 'triple_top'))
def test_linked_structure_drawn_once_and_independent_swings_stay_separate(flags, pattern):
    prices = triple_examples.LIFECYCLE.copy()
    # 첫 반등/되돌림이 넥라인이 되면 더블과 트리플의 후속 사건까지 하나로 연결된다.
    prices[5] = (106, 113.5, 104, 108)
    rows = unified_signals.build_timeline(triple_examples.frame_for(pattern, prices))
    watches = [o for o in rows[12]['structure_overlays'] if o['pattern'].endswith(pattern.split('_')[1])]
    assert len(watches) == len({o['event_id'] for o in watches}) == 2
    row = rows[14]
    signal, = [s for s in row['signals'] if s['stage'] == 'structure' and pattern in s['sources']]
    assert pattern.replace('triple', 'double') in signal['sources']
    overlay, = [o for o in row['structure_overlays'] if o['event_id'] == signal['id']]
    assert overlay['pattern'] == pattern and len(overlay['body']) == 5


def test_expiry_marked_inactive_and_removed_after_ending(flags):
    frame = bottom.bars(bottom.SETUP + [(104, 106, 103, 104)] * (chart_structure.CONFIRM_WAIT_BARS + 2))
    rows = unified_signals.build_timeline(frame)
    def matches(row):
        return [o for o in row['structure_overlays'] if o['pattern'] == 'double_bottom']
    watch, = matches(rows[-3])
    ended, = matches(rows[-2])
    assert watch['active'] and watch['stage'] == 'watch'
    assert not ended['active'] and ended['stage'] == 'expired'
    assert matches(rows[-1]) == []


def test_api_off_unavailable_and_selected_day(flags, monkeypatch):
    frame = rounded_examples.frame_for('rounded_top')
    monkeypatch.setattr(unified_signals.drop, 'closed_daily_through', lambda day, now: frame[frame.open_time.dt.date <= day])
    monkeypatch.setattr(unified_signals.journal, 'load_drawing_versions', lambda as_of: dict(versions=[], status='absent'))
    url = '/api/unified-signals?date=2022-01-19'
    with TestClient(app) as client:
        selected = client.get(url).json()
        matches = [o for o in selected['structure_overlays'] if o['pattern'] == 'rounded_top']
        assert [(o['stage'], o['retest']['date']) for o in matches] == [('structure', selected['date'])]
        monkeypatch.setattr(flags, 'ENABLE_STRUCTURE_OVERLAYS', False)
        assert client.get(url).json() == {k: v for k, v in selected.items() if k != 'structure_overlays'}
        monkeypatch.setattr(flags, 'ENABLE_STRUCTURE_OVERLAYS', True)
        frame.loc[18, 'close'] = float('nan')
        unavailable = client.get(url).json()
        assert unavailable['decision']['stage'] == 'unknown' and unavailable['structure_overlays'] == []


@pytest.mark.parametrize('pattern', ('double_bottom', 'double_top', 'triple_bottom', 'triple_top',
                                     'rounded_bottom', 'rounded_top'))
def test_annotations_are_separate_intervals_of_observed_wicks(flags, pattern):
    frame, _ = pattern_case(pattern)
    field = 'low' if pattern.endswith('_bottom') else 'high'
    prices = dict(zip(frame.open_time.dt.strftime('%Y-%m-%d'), frame[field], strict=True))
    rows = unified_signals.build_timeline(frame)
    for row in rows:
        for item in (o for o in row['structure_overlays'] if o['pattern'] == pattern):
            body, curves = item['body'], item['annotation_curves']
            end = ''
            for curve in curves:
                samples = curve['samples']
                days = [p['date'] for p in samples]
                assert days == [d for d in prices if days[0] <= d <= days[-1]]
                assert end < days[0] <= curve['pivot_date'] <= days[-1] <= row['date']
                assert samples == [dict(date=d, price=prices[d]) for d in days]
                end = days[-1]
            if pattern.startswith('rounded_'):
                curve, = curves
                assert [p['date'] for p in curve['samples']] == [p['date'] for p in body]
                assert len(curve['samples']) == 17 and curve['pivot_date'] in [p['date'] for p in body[8:13]]
            else:
                assert [c['pivot_date'] for c in curves] == [p['date'] for p in body[::2]]
                if row['date'] == body[-1]['date']:
                    # 마지막 시험의 오른쪽 날개는 이후 마감봉이 도착해야 그릴 수 있다.
                    assert curves[-1]['samples'][-1]['date'] == curves[-1]['pivot_date']


def test_annotation_stops_at_next_test_and_keeps_immediate_overshoot():
    # 시험 다음날 한 번 더 낮아진 저가, 이틀 반등, 그 뒤 새 저가. 마지막 저가는 다른 굴곡이다.
    lows = [112, 109, 105, 100, 104, 108, 111, 115, 113, 111, 109, 106, 104, 103, 102, 101,
            99, 103, 105, 98]
    bars = list(bottom.bars([(v+1, v+2, v, v+1) for v in lows]).itertuples(index=False))
    days = [b.open_time.date().isoformat() for b in bars]
    indices = {d: i for i, d in enumerate(days)}
    body = [dict(date=days[i], price=price) for i, price in ((3, 100), (7, 117), (15, 101))]
    src = dict(status='maintained')

    def windows(available):
        return _annotation_curves('double_bottom', src, body, available, indices)

    partial = windows(bars[:16])[-1]
    assert partial['samples'][-1] == dict(date=days[15], price=101)
    first, last = windows(bars)
    assert first['samples'][-1]['date'] < last['samples'][0]['date']
    assert last['pivot_date'] == days[15]
    assert last['samples'][-4:] == [dict(date=days[i], price=lows[i]) for i in (15, 16, 17, 18)]
