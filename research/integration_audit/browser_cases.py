"""실제 Edge가 조회한 통합 응답을 고정된 사례의 원본 OHLC와 기한에 대조한다."""
from math import isclose


CONFLICT_DAY = '2024-01-26'
REAL_CANDLES = {
    '2025-07-11': ((116010.01, 118869.98, 115222.22, 117527.66), 'none', '상승 중 반대 일봉 캔들 주의 · 매물소진'),
    '2025-07-14': ((119086.65, 123218., 118905.18, 119841.18), 'none', '상승 중 반대 일봉 캔들 주의 · 역망치형'),
    '2026-01-06': ((93859.71, 94444.44, 91262.94, 93747.97), 'conflict', '기존 롱 후보 근거 약화 · 반대 일봉 캔들 · 도지'),
}


def check_caution_day(data, frame):
    day = data['date']
    ohlc, stage, caution = REAL_CANDLES[day]
    bar = frame.loc[frame.open_time.dt.strftime('%Y-%m-%d') == day].iloc[0]
    assert (bar.open, bar.high, bar.low, bar.close) == ohlc
    assert data['decision']['stage'] == stage and caution in data['cautions']
    assert not any(s['stage'] == 'short_candidate' and s['status'] == 'new' for s in data['signals'])
    if stage == 'conflict':
        candidates = {(s['direction'], s['occurred_on']) for s in data['signals'] if s['stage'].endswith('_candidate')}
        assert candidates == {('long', '2026-01-03'), ('short', '2025-11-04')}


def scenario_inputs():
    from research.rise_response.validation import line
    from rise_examples import market_example
    from test_rapid_drop_signals import BOUNCE, DOJI, HAMMER, synthetic_frame
    from unified_examples import opposite_candidates
    falling = synthetic_frame(DOJI, BOUNCE, HAMMER)
    zone = dict(line(7, 98.), line_type='zone', price2=96., time1='2022-01-01', time2='2022-01-31')
    yield 'drop_unconfirmed', falling, [], {'2022-01-06': ['도지·지지 미확인']}
    yield 'drop_zone', falling, [zone], {'2022-01-06': ['도지·존 첫 반응']}
    yield 'surge_doji', market_example('surge_doji'), [], {'2022-01-05': ['급등 후 매물소진 주의']}
    yield 'high_retry', market_example('high_retry'), [line(7, 108.)], {'2022-01-07': ['롱 종료 검토'], '2022-01-08': ['저항 재시험 접촉']}
    frame, _ = opposite_candidates()
    yield 'two_candidates', frame, [line(7, 100.), line(8, 110.)], {'2022-01-05': ['서로 다른 양방향 후보']}


def check_scenario(name, data, frame):
    day = data['date']
    bar = frame.loc[frame.open_time.dt.strftime('%Y-%m-%d') == day].iloc[0]
    ohlc = (bar.open, bar.high, bar.low, bar.close)
    decision = data['decision']['stage']
    candidates = [(s['stage'], s['reference_price'], s['valid_through'], s['invalidation'])
                  for s in data['signals'] if s['stage'].endswith('_candidate')]
    if name.startswith('drop_'):
        assert ohlc == (97, 99, 94, 97) and '급락 국면 지속' in data['cautions']
        if name == 'drop_zone':
            assert decision == 'long_candidate' and candidates == [('long_candidate', 97, '2022-01-14', '종가 96 미만')]
        else:
            assert decision == 'watch' and data['decision']['direction'] == 'neutral' and not candidates
    elif name == 'surge_doji':
        assert ohlc == (105, 105.7, 104.5, 105.03) and decision == 'none'
        assert '상승 중 반대 일봉 캔들 주의 · 매물소진' in data['cautions'] and not candidates
    elif name == 'high_retry':
        if day == '2022-01-07':
            assert bar.close == 106.6 < 108 and decision == 'long_exit'
            assert any(s['stage'] == 'watch' and s['invalidation'] == '종가 111.201 초과' for s in data['signals'])
        else:
            assert bar.close == 107.2 < bar.high == 108 and decision == 'watch'
        assert not candidates
    elif name == 'two_candidates':
        assert ohlc == (106, 110.5, 99.9, 104) and decision == 'conflict'
        assert set(candidates) == {('long_candidate', 100, '2022-01-13', '종가 100 미만'),
                                   ('short_candidate', 110, '2022-01-13', '종가 110 이상')}


def check_fixed_conflict(data, frame, *, explanations):
    """신규 롱 회복과 714봉 된 숏 관찰. 제3의 중립 관찰은 방향 충돌에 포함되지 않는다."""
    bars = frame.set_index(frame.open_time.dt.strftime('%Y-%m-%d'))
    started = '2022-02-11'
    prior = bars.loc[(bars.index > started) & (bars.index <= CONFLICT_DAY)]
    ceiling = bars.loc['2022-01-02', 'high'] * 1.01
    swing_low = bars.loc['2024-01-12', 'low']
    assert len(prior) == 714 and isclose(ceiling, 48469.9)
    assert max(prior.close) == 47434.8 and (prior.close <= ceiling).all()
    assert prior.close.iloc[-2] < swing_low == 41500 < prior.close.iloc[-1] == 41823.51
    current = 'rise:swing-low:2024-01-12:2024-01-14:support_reclaimed:2024-01-26'
    old = 'rise:high_retry_failed:2022-02-11'
    decision = data['decision']
    assert (decision['stage'], decision['direction'], set(decision['event_ids'])) == ('conflict', 'neutral', {old, current})
    by_id = {s['id']: s for s in data['signals']}
    for key, side, status, issued, price in ((current, 'long', 'new', CONFLICT_DAY, swing_low),
                                             (old, 'short', 'maintained', started, 47990)):
        item = by_id[key]
        assert key in item['source_ids'] and item['sources'] == ['rise']
        assert (item['stage'], item['direction'], item['status']) == ('watch', side, status)
        assert (item['occurred_on'], item['reference_price'], item['valid_through']) == (issued, price, None)
    single_ids = data['context'].get('explanations', {}).get('single_bar_ids', [])
    assert (current in single_ids) == explanations and by_id[current]['invalidation'] is None
    assert old not in single_ids and by_id[old]['invalidation'] == '종가 48469.9 초과'


def check_rounded_prices(pattern, day, frame, matches):
    """17봉 관찰, 별도 돌파·접촉·후보, 12/8봉 기한과 최초 발행가를 엔진 응답 없이 정한다."""
    dates = frame.open_time.dt.strftime('%Y-%m-%d').tolist()
    today = dates.index(day) + 1
    if today == 16:
        assert not matches
        return
    bottom = pattern == 'rounded_bottom'
    candidate = 'long_candidate' if bottom else 'short_candidate'
    issue = 19 if bottom else 20
    expected = {
        17: ('watch', 'new', 17, 29), 18: ('structure', 'new', 18, 26),
        19: (candidate, 'new', issue, issue + 8) if bottom else ('structure', 'maintained', 18, 26),
        20: (candidate, 'maintained' if bottom else 'new', issue, issue + 8),
        21: ('invalidated', 'ended', 21, None), 29: ('watch', 'maintained', 17, 29), 30: ('expired', 'ended', 30, None),
    }
    stage, status, issued, deadline = expected[today]
    item, = matches
    def dated(n):
        return f'2022-01-{n:02}'
    assert (item['stage'], item['status'], item['occurred_on']) == (stage, status, dated(issued))
    assert item['valid_through'] == (dated(deadline) if deadline else None)
    shape = item['rounded']
    assert shape['started_on'] == shape['boundary_on'] == dated(1) and shape['detected_on'] == dated(17)
    edge = frame.high.iloc[0] if bottom else frame.low.iloc[0]
    extreme = frame.low.iloc[:17].min() if bottom else frame.high.iloc[:17].max()
    assert shape['boundary_price'] == edge and shape['detected_close'] == frame.close.iloc[16]
    assert shape['issued_close'] == frame.close.iloc[issued - 1]
    for phase, i in zip(shape['phases'], (0, 4, 8, 12), strict=True):
        a, b = frame.close.iloc[i], frame.close.iloc[i + 4]
        assert (phase['start_on'], phase['end_on'], phase['start_price'], phase['end_price']) == (dates[i], dates[i + 4], a, b)
        assert isclose(phase['change_pct'], (b / a - 1) * 100, abs_tol=1e-9)
    before_break = today in (17, 29, 30)
    reference = extreme if before_break else edge
    sign = '미만' if bottom else '초과' if before_break else '이상'
    assert item['reference_price'] == reference and item['invalidation'] == f'종가 {reference:g} {sign}'
    assert shape['confirmed_on'] == (None if before_break else dated(18))
    assert shape['retest_on'] == (dated(19) if today in (19, 20, 21) else None)
