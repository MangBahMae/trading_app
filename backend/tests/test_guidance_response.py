"""합성 시세에서 실제 원본 전이와 안내의 가격·비교 연산·발행 순서를 대조한다."""
from datetime import date

from app.services import guidance_response as guidance
from app.services import rapid_drop_signals as drop, rise_response, unified_sources
from rise_support_examples import support_example
from test_rapid_drop_signals import BOUNCE, DOJI, HAMMER, RED, known_support, synthetic_frame
from test_rise_support import example, versions


def rise_guide(row, kind, *, origins=None, drawings=(), bar=None):
    origins = origins or {}
    event = next(e for e in [*row['events'], *origins.values()] if e['kind'] == kind)
    fact = next(f for f in unified_sources.rising(row, origins) if f.id == event['id'])
    return guidance.rising(fact, row, row['date'], origins=origins, versions=drawings, bar=bar)


def prices(step):
    return [(c['field'], c['op'], c['value']) for c in step['conditions'] if c['op']]


def test_same_version_rise_break_touch_candidate_and_reclaim(tmp_path):
    frame, jsonl, _ = example(tmp_path, 'support_fail')
    drawings = versions(jsonl)
    rows = rise_response.build_timeline(frame, drawings)
    bar = frame.iloc[1]
    result = rise_guide(rows[1], 'support_break', drawings=drawings, bar=bar)
    lo = next(e['price'] for e in rows[1]['events'] if e['kind'] == 'support_break')
    touch, reject = result['next_steps']
    assert prices(touch) == [('previous_close', 'lt', lo), ('open', 'lte', lo), ('high', 'gte', lo)]
    assert prices(reject) == [('close', 'lt', lo), ('close', 'lt', bar.close)]
    assert reject['conditions'][1]['dynamic']
    assert rise_guide(rows[2], 'support_retest_touch')['next_steps'] == []
    origin = next(e for e in rows[2]['events'] if e['kind'] == 'support_retest_short')
    ongoing = rise_guide(rows[3], 'support_retest_short', origins={origin['id']: origin})
    assert not ongoing['next_steps'] and ongoing['exits'][0]['conditions'][0]['op'] == 'gte'
    assert rise_guide(rows[4], 'support_reclaimed')['availability'] == 'ended'


def test_ema_rejection_uses_day_specific_ema_and_independent_high_release():
    frame, _ = support_example('ema_resist_fail')
    rows = rise_response.build_timeline(frame)
    contact, rejected, held = rows[222:225]
    result = rise_guide(contact, 'resistance_touch')
    step, = result['next_steps']
    event = next(e for e in contact['events'] if e['kind'] == 'resistance_touch')
    assert prices(step) == [('close', 'lt', event['touch_low']), ('close', 'lt', event['price']),
                            ('close', 'lt', event['price'])]
    assert [c['dynamic'] for c in step['conditions']] == [False, False, True]
    watch = next(e for e in rejected['events'] if e['kind'] == 'resistance_rejected')
    held_rule = rise_guide(held, 'resistance_rejected', origins={watch['id']: watch})
    assert prices(held_rule['exits'][0]) == [('close', 'gt', held['details']['market']['ema50'])]
    assert held_rule['exits'][0]['stage'] == 'released'
    assert not held_rule['next_steps']
    peak = next(e for e in rejected['events'] if e['kind'] == 'high_retry_failed')
    peak_rule = rise_guide(rejected, 'high_retry_failed')
    assert prices(peak_rule['exits'][0]) == [('close', 'gt', peak['watch_breakout'])]
    assert peak_rule['exits'][0]['stage'] == 'released'
    assert not peak_rule['next_steps'] and peak_rule['availability'] == 'no_followup'


def test_manual_resistance_contact_end_watch_invalidation_and_price_release():
    frame, _ = support_example('support_fail')
    frame[['open', 'high', 'low', 'close']] = [
        (95, 97, 94, 96), (96, 99, 95, 98), (98, 101, 97, 99),
        (99, 99.5, 95, 96), (96, 104, 95, 103)]

    def at_zone_end(day):
        zone = dict(kind='zone', key='z', support_id='z', known_from='2022-01-01',
                    through=day, end=day, bottom=100, top=102)
        return rise_response.build_timeline(frame, [zone]), [zone]

    contact_only, drawings = at_zone_end('2022-01-03')
    contact = rise_guide(contact_only[2], 'resistance_touch', drawings=drawings)
    assert not contact['next_steps'] and [s['stage'] for s in contact['exits']] == ['released']
    assert not any(e.get('version') == 'z' for e in contact_only[3]['events'])

    cutoff, drawings = at_zone_end('2022-01-04')
    watch = rise_guide(cutoff[3], 'resistance_rejected', drawings=drawings)
    terminal, = (e for e in cutoff[4]['events'] if e['kind'] == 'resistance_watch_ended')
    assert not watch['next_steps'] and [s['stage'] for s in watch['exits']] == [terminal['lifecycle']] == ['invalidated']

    intact, drawings = at_zone_end('2022-01-05')
    price_exit, version_exit = rise_guide(intact[3], 'resistance_rejected', drawings=drawings)['exits']
    recovered, = (e for e in intact[4]['events'] if e['kind'] == 'resistance_watch_released')
    assert price_exit['stage'] == recovered['lifecycle'] == 'released'
    assert prices(price_exit) == [('close', 'gt', 102)] and recovered['confirmation_close'] == 103
    assert version_exit['stage'] == 'invalidated' and not prices(version_exit)

    # 같은 봉의 종가는 옛 상단을 넘지만, 버전이 먼저 끝났으면 가격 돌파로 해제되지 않는다.
    manual = dict(drawings[0], through='2022-01-04', end='2022-01-20')
    removed = rise_response.build_timeline(frame, [manual])
    rule = rise_guide(removed[3], 'resistance_rejected', drawings=[manual])
    assert '같은 수동 저항 버전이 유효' in rule['exits'][0]['sequence']
    assert [e['kind'] for e in removed[4]['events'] if e.get('version') == 'z'] == ['resistance_watch_ended']


def test_trend_wick_uses_selected_day_projection_not_tomorrows(tmp_path):
    frame, path, _ = example(tmp_path, 'trendline')
    rows = rise_response.build_timeline(frame, versions(path))
    wick = rise_guide(rows[2], 'trendline_wick_recovery')['next_steps'][0]
    level = next(l for l in rows[2]['details']['drawings']['levels'] if l['kind'] == 'trend')
    assert wick['stage'] == 'long_exit'
    assert prices(wick) == [('previous_close', 'gte', level['price']), ('close', 'lt', level['price'])]
    assert all(c['dynamic'] for c in wick['conditions'])
    assert rise_guide(rows[3], 'trendline_exit_long')['availability'] == 'no_followup'


def drop_guide(row, day, kind=None, **kwargs):
    if kind:
        event = next(s for s in [*row['signals'], *row['maintained_candidates']] if s['type'] == kind)
        identity = event['id']
    else:
        identity = row['active_anchors'][0]['id']
    fact = next(f for f in unified_sources.falling(row, day) if f.id == identity)
    return guidance.falling(fact, row, day, cfg=drop.config(), **kwargs)


def test_manual_first_and_maintained_candidates_are_never_promoted_again():
    rows = drop.build_timeline(synthetic_frame(DOJI, BOUNCE, HAMMER), (known_support(),))
    first = drop_guide(rows['2022-01-06'], '2022-01-06', 'manual_first_long')
    assert not first['next_steps']
    assert {s['through'] for s in first['exits']} == {'2022-01-14'}
    assert ('close', 'lt', 96) in [p for s in first['exits'] for p in prices(s)]
    assert ('close', 'lt', DOJI[2]) in [p for s in first['exits'] for p in prices(s)]
    later = drop_guide(rows['2022-01-07'], '2022-01-07', 'manual_first_long')
    assert not later['next_steps'] and later['exits'] == first['exits']
    finished = drop_guide(rows['2022-01-08'], '2022-01-08', 'manual_retest_long')
    assert not finished['next_steps']
    assert ('close', 'lt', HAMMER[2]) in [p for s in finished['exits'] for p in prices(s)]


def test_auto_retest_requires_close_inside_and_expiry_has_no_new_candidate():
    rows = drop.build_timeline(synthetic_frame(RED, (91, 96, 90.5, 95, 100), (91, 92, 90, 91, 90)))
    anchor = rows['2022-01-06']['active_anchors'][0]
    first = drop_guide(rows['2022-01-06'], '2022-01-06')
    bounce, retest = first['next_steps']
    assert prices(bounce)[0] == ('close', 'gte', anchor['reference_price'] * (1 + drop.config().rebound))
    assert ('close', 'lte', anchor['top']) in prices(retest)
    assert ('close', 'gte', anchor['bottom']) in prices(retest)
    assert not drop_guide(rows['2022-01-08'], '2022-01-08', 'auto_retest_long')['next_steps']
    last_bounce_day = drop_guide(rows['2022-01-06'], '2022-01-13')
    assert [s['stage'] for s in last_bounce_day['next_steps']] == ['watch']
    last = drop_guide(rows['2022-01-06'], '2022-01-14')
    assert not last['next_steps'] and [s['stage'] for s in last['exits']] == ['expired']
    assert not drop_guide(rows['2022-01-06'], '2022-01-07', issued_drop_retests={anchor['id']})['next_steps']


def test_manual_reclaim_is_separate_from_first_support_and_does_not_offer_promotion():
    levels = (known_support(),)
    rows = drop.build_timeline(synthetic_frame((97, 97, 92, 93, 100), DOJI), levels)
    row = rows['2022-01-07']
    result = drop_guide(row, '2022-01-07', 'support_recovery_trap')
    assert not any(s['type'] == 'manual_first_long' for s in row['signals'])
    assert not result['next_steps'] and result['availability'] == 'no_followup'


def test_contact_and_close_above_band_are_single_day_observations():
    for candle, kind in [((92, 92.1, 90.8, 91, 100), 'retest_watch'),
                         ((99, 100, 90.5, 99, 90), 'strong_recovery_observed')]:
        row = drop.build_timeline(synthetic_frame(RED, (91, 96, 90, 95, 100), candle))['2022-01-08']
        result = drop_guide(row, '2022-01-08', kind)
        assert not result['next_steps'] and result['availability'] == 'no_followup'


def test_known_zone_end_limits_lifetime_instead_of_future_query_cutoff():
    row = drop.build_timeline(synthetic_frame(DOJI), (known_support(),))['2022-01-06']
    zone = dict(key=known_support().key, kind='zone', end='2022-01-09', through='2022-01-06')
    result = drop_guide(row, '2022-01-06', 'manual_first_long', versions=[zone])
    assert {s['through'] for s in result['exits']} == {'2022-01-09'}


def test_last_manual_candidate_bar_accounts_for_version_change_before_max_age_expiry():
    frame = synthetic_frame(DOJI, *([BOUNCE] * 9))
    last = date(2022, 1, 14)
    next_day = '2022-01-15'
    old = known_support(through=last)
    new = known_support(key='zone:v2', known_from=date.fromisoformat(next_day))
    prior_guidance = None
    for levels, event_kind, reason in [
        ((old, new), 'candidate_replaced', 'support_version_replaced'),
        ((old,), 'candidate_expired', 'support_version_ended'),
        ((known_support(),), 'candidate_expired', 'max_age'),
    ]:
        rows = drop.build_timeline(frame, levels)
        final = rows[last.isoformat()]
        candidate, = final['maintained_candidates']
        outcome, = (e for e in rows[next_day]['raw_events'] if e['candidate_id'] == candidate['id'])
        assert (outcome['kind'], outcome['terminal_reason']) == (event_kind, reason)
        rule = drop_guide(final, last.isoformat(), 'manual_first_long')
        assert not rule['next_steps'] and [s['stage'] for s in rule['exits']] == ['invalidated', 'expired']
        assert {s['through'] for s in rule['exits']} == {last.isoformat()}
        if prior_guidance is not None:
            assert rule == prior_guidance
        prior_guidance = rule


def test_manual_version_termination_precedes_simultaneous_price_failure_before_deadline():
    frame = synthetic_frame(DOJI, BOUNCE, RED)
    cutoff = known_support(through=date(2022, 1, 7))
    replacement = known_support(key='zone:v2', known_from=date(2022, 1, 8))
    before = None
    for levels, expected in [
        ((cutoff, replacement), 'support_version_replaced'),
        ((cutoff,), 'support_version_ended'),
        ((known_support(),), 'manual_zone_or_first_low_broken'),
    ]:
        rows = drop.build_timeline(frame, levels)
        prior = rows['2022-01-07']
        candidate, = prior['maintained_candidates']
        event, = (e for e in rows['2022-01-08']['raw_events'] if e['candidate_id'] == candidate['id'])
        assert RED[3] < min(candidate['reaction_low'], cutoff.bottom)
        assert event['terminal_reason'] == expected
        rule = drop_guide(prior, '2022-01-07', 'manual_first_long')
        version_change, version_end, expiry, lower, initial, reaction = rule['exits']
        assert [s['stage'] for s in (version_change, version_end, expiry)] == ['invalidated', 'expired', 'expired']
        assert '교체·종료를 먼저' in expiry['sequence']
        assert all('같은 수동 버전과 기한이 유효' in s['sequence'] for s in (lower, initial))
        assert '기준대가 유효' in reaction['sequence']
        if before:
            assert rule == before
        before = rule
