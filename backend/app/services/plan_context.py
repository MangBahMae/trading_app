"""마감 시점에 이미 관찰된 가격·사건만으로 통합 판정의 보조 근거를 설명한다."""
from collections import Counter
from math import isclose, isfinite
from statistics import fmean

from app.services import breakout_retest


DRAWING_NAMES = {'horizontal': '수평선', 'zone': '존', 'trend': '추세선'}
SIDES = {'long': '롱', 'short': '숏'}
BREAKS = {
    'breakout_up': ('long', '상향 돌파'), 'break_down': ('short', '하향 이탈'),
    'retest_below': ('short', '저항 재시험'), 'breakdown_failed': ('long', '하향 이탈 후 회복'),
    'breakout_failed': ('short', '상향 돌파 실패'), 'reclaim_failed': ('short', '회복 후 재이탈'),
}


def _known_volume(bar):
    value = getattr(bar, 'volume', None)
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if isfinite(value) and value >= 0 else None


def _volume(bars, context, multiple):
    n = context['volume_bars']
    current = _known_volume(bars[-1])
    sample = [_known_volume(b) for b in bars[-n - 1:-1]]
    mean = fmean(sample) if len(sample) == n and None not in sample else None
    ratio = context['volume_ratio']  # 원본 급락 엔진의 당일 거래량 / 직전 n봉 평균
    if current is None:
        state, label = 'missing', '거래량 미확인 · 당일 값 없음'
    elif len(sample) < n:
        state, label = 'insufficient_history', f'거래량 미확인 · 직전 {n}봉 미충족'
    elif mean is None:
        state, label = 'missing', f'거래량 미확인 · 직전 {n}봉에 결측'
    elif mean == 0:
        state, label = 'zero_baseline', f'거래량 미확인 · 직전 {n}봉 평균이 0'
    elif ratio is None or not isfinite(ratio):
        state, label = 'missing', '거래량 비율 미확인'
    else:
        if current == 0:
            state, comparison = 'zero', '당일 거래량 0'
        elif ratio >= multiple:
            state, comparison = 'high', '고거래량'
        elif ratio < 1:
            state, comparison = 'low', '평균 미만'
        elif ratio > 1:
            state, comparison = 'above_average', '평균 초과'
        else:
            state, comparison = 'average', '평균과 일치'
        comparison = comparison if state in ('average', 'above_average', 'low') else '평균 대비 ' + comparison
        label = f'거래량 {ratio:.2f}배 · 직전 {n}봉 {comparison}'
    return dict(state=state, current=current, prior_mean=mean,
                ratio=ratio if current is not None and mean and ratio is not None and isfinite(ratio) else None,
                lookback=n, label=label)


def describe_slope(context):
    recent, prior = context['slope_recent'], context['slope_previous']
    if recent is None:
        return dict(direction='unknown', change='unknown', label='종가 로그 기울기 미확인 · 마감봉 부족')
    direction = 'up' if recent > 0 else 'down' if recent < 0 else 'flat'
    trend = {'up': '상승', 'down': '하락', 'flat': '평탄'}[direction]
    if prior is None:
        change, text = 'unknown', f'{trend} · 직전 구간 부족'
    elif recent == 0:
        change, text = 'flat', '평탄' if prior == 0 else '상승 후 평탄' if prior > 0 else '하락 후 평탄'
    elif prior == 0:
        change, text = 'started', f'평탄에서 {trend} 전환'
    elif recent * prior < 0:
        change, text = 'reversed', '하락에서 상승 전환' if recent > 0 else '상승에서 하락 전환'
    elif isclose(abs(recent), abs(prior), rel_tol=1e-12, abs_tol=1e-15):
        change, text = 'steady', f'{trend} 속도 유지'
    elif abs(recent) > abs(prior):
        change, text = 'accelerating', f'{trend} 가속'
    else:
        change, text = 'slowing', f'{trend} 둔화'
    return dict(direction=direction, change=change, label=f'종가 로그 기울기 · {text}')


def _nearby(day, bar, versions, structures, signals, breakout, swings):
    # 수동 경계와 넥라인은 실제 관찰일의 종가 위·아래에서 비교한다. 존 내부는 양쪽 경계를 쓴다.
    close = bar.close
    levels = []
    for v in versions:
        if not v['known_from'] <= day <= v['through']:
            continue
        lo, hi = breakout_retest._bounds(v, bar)
        levels.extend((p, DRAWING_NAMES[v['kind']], v['key']) for p in dict.fromkeys((lo, hi)))
    for s in filter(None, structures):
        if s['status'] == 'ended' or s.get('publication') == 'pending':
            continue
        neck = s.get('neckline')
        if neck:
            levels.append((neck['price'], '구조 넥라인', s['id']))
        top = 'top' in s['structure_id'].split(':')[0]
        extreme = s.get('extreme') or s.get('first_high' if top else 'first_low')
        if not extreme and s.get('tests'):
            extreme = s['tests'][0]
        if extreme and (top and extreme['price'] > close or not top and extreme['price'] < close):
            levels.append((extreme['price'], '구조 고점' if top else '구조 저점', s['id']))
    active_breaks = {e['id']: e for e in breakout['active'] if e['type'] in ('long_candidate', 'short_candidate')}
    for s in signals:
        if s['stage'] not in ('long_candidate', 'short_candidate') or s['status'] == 'ended':
            continue
        price = s['reference_price']
        original = next((active_breaks[k] for k in s['source_ids'] if k in active_breaks), None)
        if original:
            # 기울어진 도형은 발행 당시 고정 가격 대신 당일의 유효 경계를 쓴다.
            price = original['current_top' if s['direction'] == 'long' else 'current_bottom']
        if price is not None and (s['direction'] == 'long' and price < close or s['direction'] == 'short' and price > close):
            levels.append((price, SIDES[s['direction']] + ' 후보 기준', s['id']))
    for key, name in [('swing_highs', '확정 스윙 고점'), ('swing_lows', '확정 스윙 저점')]:
        if swings[key]:
            point = swings[key][-1]
            if (key == 'swing_highs' and point['price'] > close or key == 'swing_lows' and point['price'] < close):
                levels.append((point['price'], f"{name} ({point['date']})", None))

    def nearest(above):
        eligible = (level for level in levels if (level[0] > close if above else level[0] < close))
        chosen = min(eligible, key=lambda level: abs(level[0] - close), default=None)
        if chosen is None:
            return None
        price, source, identity = chosen
        distance = float(abs(price - close))
        return dict(price=float(price), distance=distance, distance_pct=100 * distance / close,
                    source=source, source_id=identity)

    return nearest(True), nearest(False)


def _situations(day, decision, signals, breakout):
    selected = {s['id']: s for s in signals}
    current = {(k, s['direction']): s['id'] for s in signals if s['status'] != 'ended' for k in s['source_ids']}
    phases = {}
    for identity in decision['event_ids']:
        s = selected.get(identity)
        if not s or s['direction'] not in SIDES or s['stage'] not in ('watch', 'structure', 'short_candidate', 'long_candidate'):
            continue
        side = s['direction']
        if s['stage'] == 'structure':
            phase = '넥라인 상향 돌파' if side == 'long' else '넥라인 하향 이탈'
        elif s['stage'].endswith('_candidate') and s.get('retest_on'):
            phase = '지지 재시험' if side == 'long' else '저항 재시험'
        else:
            phase = s['label']
        if s['occurred_on'] != day:
            phase += ' 유지 중인 날'
        phases[identity] = (side, phase)
    for e in breakout['events']:
        if e['type'] in BREAKS:
            side, phase = BREAKS[e['type']]
            identity = current.get((e['id'], side))
            if identity:
                phases.setdefault(identity, (side, phase))
    # 같은 사건의 여러 출처는 이미 통합 ID 하나다. 다른 ID가 같은 단계 문구를
    # 공유할 때만 발생일·가격을 구분해 유지 후보가 새 후보 설명을 덮지 않게 한다.
    counts = Counter(phases.values())
    situations = []
    signatures = {}
    for identity, (side, phase) in phases.items():
        if counts[side, phase] > 1:
            s = selected[identity]
            price = s['reference_price']
            basis = f"발생 {s['occurred_on']}" + (f' · 기준 {price}' if price is not None else '')
            phase = f'{phase} ({basis})'
        signatures.setdefault((side, phase), []).append(identity)
    for (side, phase), identities in signatures.items():
        if len(identities) == 1:
            situations.append((side, phase))
        else:
            situations.extend((side, f'{phase} · {identity}') for identity in identities)
    return situations


def explain(*, bars, rise, breakout, structures, versions, context, decision, signals, candles, volume_multiple):
    day, bar = rise['date'], bars[-1]
    volume = _volume(bars, context, volume_multiple)
    slope = describe_slope(context)
    resistance, support = _nearby(day, bar, versions, structures, signals, breakout, rise['details']['market'])
    evidence, cautions = [], []
    situations = _situations(day, decision, signals, breakout)
    daily_move = None
    if len(bars) >= 2:
        daily_move = 'up' if bar.close > bars[-2].close else 'down' if bar.close < bars[-2].close else 'flat'
    daily = {'up': '전일 대비 종가 상승', 'down': '전일 대비 종가 하락', 'flat': '전일 대비 종가 보합',
             None: '직전 마감봉 없음'}[daily_move]
    if not situations and daily_move and volume['state'] in ('high', 'low', 'above_average'):
        evidence.append(f"{daily} · {volume['label']}")
    for side, phase in situations:
        trend, other = ('up', 'down') if side == 'long' else ('down', 'up')
        if volume['state'] in ('high', 'above_average', 'average', 'low', 'zero'):
            lines = cautions if daily_move == other or volume['state'] in ('low', 'zero') else evidence
            lines.append(f"{phase} · {daily} · {volume['label']}")
        if slope['direction'] in (trend, other):
            lines = evidence if slope['direction'] == trend else cautions
            lines.append(f"{phase} · {slope['label']}")
        elif slope['direction'] == 'flat':
            evidence.append(f"{phase} · {slope['label']}")
        aligned = [f"EMA{x['period']}" for x in context['ema'] if x['direction'] == trend]
        if aligned:
            way = '상승' if side == 'long' else '하락'
            evidence.append(f"{SIDES[side]} 관점과 같은 방향 · {'·'.join(aligned)} {way}")
        ema_opposed = [f"EMA{x['period']}" for x in context['ema'] if x['direction'] == other]
        if ema_opposed:
            way = '하락' if side == 'long' else '상승'
            cautions.append(f"{SIDES[side]} 관점과 반대 · {'·'.join(ema_opposed)} {way}")
        for candle in candles:
            if candle.direction not in SIDES:
                continue
            lines = evidence if candle.direction == side else cautions
            relation = '같은 방향' if candle.direction == side else '반대 방향'
            at_zone = ' · 당일 존 접촉' if candle.near_zone else ''
            lines.append(f"{SIDES[side]} 관점과 {relation}의 일봉 캔들 · {candle.text}{at_zone}")
    return dict(volume=volume, slope=slope, resistance=resistance, support=support,
                evidence=list(dict.fromkeys(evidence)), cautions=list(dict.fromkeys(cautions)))
