"""원본 엔진이 계산한 가격·속도·거래량을 선택일의 설명과 주의사항으로 옮긴다."""
from datetime import date

import pandas as pd

from app.services import breakout_retest, chart_structure, dashboard, rise_market
from app.services.plan_context import DRAWING_NAMES, describe_slope, explain

EMA_PERIODS = (20, 50, 200)


def market_frame(frame):
    columns = ['EMA9', *(f'EMA{period}' for period in EMA_PERIODS)]
    averages = frame if all(col in frame for col in columns) else dashboard.pipeline.ma_regime.compute_ma_regime(frame)
    return averages[['close', *columns]].assign(state=dashboard.market_state.compute_market_state(averages)['state'])


def candle_reactions(frame, versions):
    # 기존 캔들 패턴 엔진이 요구하는 존 좌표를 당시 실제 관찰 가능 기간으로 한정한다.
    zones = [dict(line_type='zone', time1=v['known_from'], time2=v['through'], price1=v['bottom'], price2=v['top'])
             for v in versions if v['kind'] == 'zone']
    return dashboard.candle_patterns.compute_candle_pattern_signals(
        frame.assign(volume=chart_structure.normalized_volume(frame)), zones=zones)


def _comparison(value, other, higher, lower, equal):
    if pd.isna(value) or pd.isna(other):
        return 'unknown'
    return higher if value > other else lower if value < other else equal


def _speed_change(recent, prior):
    if recent is None or prior is None:
        return None
    if recent == 0:
        return '종가 기울기 보합'
    if recent * prior <= 0:
        return '종가 기울기 상승 전환' if recent > 0 else '종가 기울기 하락 전환'
    trend = '상승' if recent > 0 else '하락'
    change = _comparison(abs(recent), abs(prior), '확대', '둔화', '유지')
    return f'종가 기울기 · {trend} 속도 {change}'


def _swing_slopes(market):
    # 상승 대응 엔진이 이 날짜까지 확정한 마지막 동종 스윙 사이의 가격 변화다.
    slopes = []
    for kind in ('high', 'low'):
        points = market[f'swing_{kind}s']
        if len(points) < 2:
            continue
        first, last = points[-2:]
        bars = (date.fromisoformat(last['date']) - date.fromisoformat(first['date'])).days
        slopes.append(dict(kind=kind, start=first, end=last, bars=bars,
                           price_per_bar=(last['price'] - first['price']) / bars))
    return slopes


def _levels(bar, previous_close, day, versions, rise, breakout_events):
    values, overhead, support = [], [], []
    states = {}
    for level in rise['details']['drawings']['levels']:
        states.setdefault(level['version'], []).append(level['state'])
    reactions = {}
    for event in breakout_events:
        if event['status'] == 'new':
            reactions.setdefault(event['version_id'], []).append(event['label'])
    for item in versions:
        if not item['known_from'] <= day <= item['through']:
            continue
        lo, hi = breakout_retest._bounds(item, bar)
        name = DRAWING_NAMES[item['kind']]
        if bar.close < lo:
            overhead.append(lo)
            position = '종가가 아래'
        elif bar.close > hi:
            support.append(hi)
            position = '종가가 위'
        else:
            position = '종가가 범위 안'
        facts = list(dict.fromkeys(states.get(item['key'], ())))
        if item['kind'] == 'zone':
            # 최초 관찰일의 전일에는 이 버전이 없었다. 이전 종가로 새 존의 이탈을 소급하지 않는다.
            prior = previous_close if item['known_from'] < day else None
            reaction = dashboard.zone_signals._classify_day(bar.open, bar.high, bar.low, bar.close,
                                                           prior, hi, lo, first_touch_only=True)
            if reaction:
                facts.append(reaction[0])
        original = reactions.get(item['key'], ())
        facts.extend(original)
        touched = bar.low <= hi and bar.high >= lo
        if touched:
            facts.insert(0, '당일 봉 접촉')
        if touched or original:
            facts.append(f'고가 {bar.high:,.2f} · 저가 {bar.low:,.2f} · 종가 {bar.close:,.2f}')
        bounds = f'{lo:,.2f}~{hi:,.2f}' if hi != lo else f'{lo:,.2f}'
        values.append(' · '.join([f"{name} {item['key']} ({bounds})", position, *dict.fromkeys(facts)]))
    return values, min(overhead, default=None), max(support, default=None)


def describe(index, averages, bar, rise, facts, versions, decision, signals, *, drawings_known, breakout_events=(),
             extended=False, candles=()):
    current = averages.iloc[index]
    previous = averages.iloc[index - 1] if index else None
    emas = []
    for period in EMA_PERIODS:
        key = f'EMA{period}'
        value = current[key]
        emas.append(dict(period=period, value=None if pd.isna(value) else float(value),
                         direction=_comparison(value, previous[key] if previous is not None else None, 'up', 'down', 'flat'),
                         position=_comparison(bar.close, value, 'above', 'below', 'at')))
    prior_close = previous['close'] if previous is not None else None
    levels, overhead, support = _levels(bar, prior_close, rise['date'], versions, rise, breakout_events)
    if not levels:
        levels.append('당시 기록된 유효 수동 도형 없음' if drawings_known else '당시 수동 도형 이력 미확인')
    context = {key: facts[key] for key in ('slope_recent', 'slope_previous', 'slope_bars',
                                           'volume_ratio', 'volume_bars', 'candle_shape')}
    context.update(ema=emas, levels=levels, swing_slopes=_swing_slopes(rise['details']['market']))
    state = current['state']
    phase, price = facts['drop_phase'], facts['price_phase']
    recent, prior = facts['slope_recent'], facts['slope_previous']
    evidence = [rise['market'], price]
    if not extended and (speed := _speed_change(recent, prior)):
        evidence.append(speed)
    if isinstance(state, str):
        evidence.insert(0, f'기존 시장 상태 · {state}')
    if previous is None:
        # 첫 봉의 몸통은 확인할 수 있어도 이전 방향이 이어졌는지는 판단할 수 없다.
        label = '시장 방향 미확인 · 첫 마감봉'
        evidence = ['직전 마감봉 없음', *facts['surge_sources']]
    elif phase in ('sharp_drop', 'post_drop'):
        label = '급락 진행' if phase == 'sharp_drop' else '급락 후 관찰'
        change = describe_slope(context)['change'] if extended else None
        if facts['accelerating'] and (not extended or change == 'accelerating'):
            label += ' · 하락 가속'
        elif recent is not None and prior is not None and prior < recent < 0 and (not extended or change == 'slowing'):
            label += ' · 하락 둔화'
    elif facts['surge_sources']:
        label = '급등 · ' + ' · '.join(facts['surge_sources'])
    elif price != '가격 상승 근거 미확인':
        label = price
    else:
        label = f'{state} 유지' if state in ('상승', '하락') else (state or rise['market'])
    market = dict(label=label, evidence=list(dict.fromkeys(evidence)))
    caution = []
    direction = decision['direction']
    if decision['stage'] == 'conflict':
        caution.append('서로 다른 롱·숏 근거가 동시에 유효함')
    falling = phase in ('sharp_drop', 'post_drop')
    drop_watch = (facts['candle_shape'] and decision['stage'] == 'watch'
                  and any(s['id'] in decision['event_ids'] and 'rapid_drop' in s['sources'] for s in signals))
    # 충돌일에도 실제 롱 근거는 살아 있다. 대표 방향이 중립이라고 급락 위험을 지우지 않는다.
    if falling and (direction == 'long' or (extended and (drop_watch or decision['stage'] == 'conflict'))):
        caution.append('급락 국면 지속' if phase == 'sharp_drop' else '급락 후 반응 관찰 중')
    if extended and not falling and price in (rise_market.RISING, rise_market.SIDEWAYS, rise_market.DIPPING):
        opposite = [c.text.partition(' - ')[0] for c in candles if c.direction == 'short']
        if opposite:
            has_long = any(s['stage'] == 'long_candidate' and s['status'] == 'maintained' for s in signals)
            note = '기존 롱 후보 근거 약화 · 반대 일봉 캔들' if has_long else '상승 중 반대 일봉 캔들 주의'
            caution.append(f"{note} · {' / '.join(dict.fromkeys(opposite))}")
    if direction == 'long':
        if emas[-1]['position'] == 'below':
            caution.append('종가가 EMA200 아래')
        if overhead is not None:
            caution.append(f'상위 저항 {overhead:,.2f} 미회복')
    if direction == 'short':
        if emas[-1]['direction'] == 'up':
            caution.append('장기 EMA200 상승 방향')
        if support is not None:
            caution.append(f'하위 지지 {support:,.2f}')
    if rise['long_exit'] != '해당 없음':
        caution.append(rise['long_exit'])
    if decision['stage'] == 'watch' and any(
            s['id'] in decision['event_ids'] and any(src.startswith(('double_', 'triple_', 'rounded_')) for src in s['sources'])
            for s in signals):
        caution.append('넥라인 종가 돌파 전' if direction == 'long' else '넥라인 종가 이탈 전')
    return market, context, list(dict.fromkeys(caution))
