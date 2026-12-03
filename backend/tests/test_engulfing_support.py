"""합성 마감봉을 기존 엔진에 통과시켜 지지 반응의 접촉·출처·시도 식별자를 대조한다."""
import pytest

from app.services import chart_structure, engulfing_support, rapid_drop_signals as drop, unified_signals
from test_breakout_retest_engine import BASE, TREND, ZONE, bars
from test_chart_structure import BREAK, SETUP
from test_rapid_drop_signals import RED, synthetic_frame
from triple_examples import horizontal


def read(frame, versions=(), structures=()):
    observations = unified_signals._drop_inputs(frame, versions, drop.config())
    *_, (i, bar, rise, breakout, _) = chart_structure.iter_structure_inputs(frame, versions,
                                                                           drop_observations=observations)
    reactions = engulfing_support.reactions(rise['date'], bar, observation=observations[i], rise=rise,
                                            breakout=breakout, structures=structures, versions=versions,
                                            previous_bar=frame.iloc[-2] if i else None)
    return reactions, breakout, observations[i]


@pytest.mark.parametrize('kind', ['horizontal', 'zone', 'trend'])
def test_contact_is_required_even_if_distance_is_inside_existing_proximity(kind):
    v = dict(ZONE, kind=kind, top=100.)
    if kind == 'trend':
        v = dict(TREND, price1=100., price2=100.)
    prices = [(103, 105, 102, 103), (103, 104, 101, 102)]
    missed, _, _ = read(bars(prices + [(101, 106, 100.05, 104)]), [v])
    assert not missed
    actual, _, _ = read(bars(prices + [(101, 106, 100, 104)]), [v])
    hit, = actual
    assert hit['source'] == kind and hit['touched']
    assert (hit['bottom'], hit['top'], hit['close'], hit['close_response']) == (100., 100., 104., 'above')
    assert hit['version_id'] == v['key'] and hit['drawing_id'] == v['support_id']


def test_same_prices_from_later_version_do_not_leak_or_replace_original_identity():
    frame = bars([(104, 105, 103, 104), (104, 105, 103, 103.5), (103, 106, 101, 105),
                  (104, 107, 101, 106)])
    old = dict(ZONE, through='2022-01-03')
    new = dict(ZONE, key='manual:7:v2', known_from='2022-01-04')
    before = read(frame.iloc[:3], [old])[0]
    assert read(frame.iloc[:3], [new])[0] == []
    assert read(frame.iloc[:3], [old, new])[0] == before
    assert {r['version_id'] for r in before} == {old['key']}
    after = read(frame, [old, new])[0]
    assert {r['version_id'] for r in after} == {new['key']}
    assert {r['id'] for r in before}.isdisjoint(r['id'] for r in after)


def test_breakout_retest_uses_same_new_candidate_and_does_not_reuse_it_on_next_touch():
    frame = bars(BASE + [(103, 105, 101, 104), (104, 106, 101, 105)])
    issued, source, _ = read(frame.iloc[:3], [ZONE])
    event, = [e for e in source['events'] if e['type'] == 'long_candidate']
    confirmed, = [r for r in issued if event['id'] in r['source_event_ids']]
    assert confirmed['attempt_id'] == event['attempt_id']
    assert confirmed['kind'] == 'retest' and confirmed['reference_price'] == event['top']
    assert len(issued) == 1
    later, source, _ = read(frame, [ZONE])
    assert any(s['id'] == event['id'] and s['status'] == 'maintained' for s in source['active'])
    assert all(event['id'] not in r['source_event_ids'] for r in later)


def test_automatic_retest_requires_a_surviving_anchor_and_a_defending_close():
    start = (91, 96, 90.5, 95, 100)
    actual, _, row = read(synthetic_frame(RED, start, (91, 92, 90, 91, 90)))
    ref, = row.active_anchors
    retest, = [e for e in row.events if e.kind == 'auto_retest_long']
    hit, = actual
    assert (hit['source'], hit['kind'], hit['anchor_id']) == ('auto_band', 'retest', ref.id)
    assert hit['reference_price'] == ref.reference_price
    assert {retest.id, retest.candidate_id}.issubset(hit['source_event_ids'])
    assert hit['version_id'] is None
    ended, _, row = read(synthetic_frame(RED, start, (91, 92, 86, 87, 90)))
    assert any(e.kind == 'retest_observed' for e in row.events) and not row.active_anchors
    assert ended == []


def test_structural_watch_uses_original_tolerance_band_and_new_candidate_uses_neckline():
    frame = bars(SETUP + [BREAK, (110, 113, 109, 112), (112, 114, 110, 113)])
    rows = chart_structure.build_timeline(frame)
    watch = rows[len(SETUP) - 1]['signal']
    reaction, = read(frame.iloc[:len(SETUP)], structures=[watch])[0]
    price = watch['first_low']['price']
    assert reaction['structure_id'] == watch['structure_id'] and reaction['kind'] == 'low_retry'
    assert (reaction['bottom'], reaction['reference_price'], reaction['top']) == (
        price * (1 - chart_structure.LOW_TOLERANCE), price, price * (1 + chart_structure.LOW_TOLERANCE))
    assert watch['id'] in reaction['source_event_ids']
    candidate = rows[-2]['signal']
    retest, = read(frame.iloc[:-1], structures=[candidate])[0]
    assert retest['bottom'] == retest['top'] == candidate['neckline']['price']
    assert candidate['id'] in retest['source_event_ids']
    assert not read(frame, structures=[rows[-1]['signal']])[0]


def test_same_price_separate_drawings_stay_independent():
    twin = dict(horizontal(100), key='manual:8:v1', support_id='manual:8')
    frame = bars([(105, 106, 102, 105), (104, 107, 100, 106)])
    items, _, _ = read(frame, [horizontal(100), twin])
    assert len({r['id'] for r in items}) == 2
    assert {r['drawing_id'] for r in items} == {'manual:7', 'manual:8'}


def test_first_usable_trend_coordinate_does_not_reuse_yesterdays_projection_for_open_tie():
    v = dict(TREND, time2='2022-01-03', price1=106., price2=102.)
    frame = bars([(105, 107, 104, 105), (105, 106, 102, 103), (102, 107, 102, 106)])
    assert not read(frame.iloc[:2], [v])[0]
    # 첫 유효일 시가=선. 원본 동률 규칙은 그 전날 존재하지 않은 선을 비교 근거로 쓰지 않는다.
    reaction, = read(frame, [v])[0]
    assert (reaction['source'], reaction['reference_price']) == ('trend', 102.)
