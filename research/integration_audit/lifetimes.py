"""기간 내 실제로 표시한 원본 사건별 신규·유지 일수와 양방향 충돌의 근거를 집계한다."""
from collections import Counter, defaultdict
from datetime import date
from math import ceil
from statistics import median


def price_lifetimes(frame, rows):
    """도형 없는 실가격에서 PR #2 장기 원본의 최초 해제 종가를 전 구간 OHLC로 별도 계산한다."""
    from app.services import rise_response
    bars = list(frame.itertuples(index=False))
    days = [b.open_time.date().isoformat() for b in bars]
    index = {day: i for i, day in enumerate(days)}
    origin_rows = rise_response.build_timeline(frame, ())
    ema = {f'EMA{n}': frame.close.ewm(span=n, adjust=False, min_periods=n).mean().tolist() for n in (50, 200)}
    active_days = defaultdict(list)
    observed_days = defaultdict(list)
    origins, pivot_lows = {}, {}
    for i, (raw, row) in enumerate(zip(origin_rows, rows, strict=True)):
        for event in raw['events']:
            if event['kind'] == 'support_break' and event['source'] == 'swing_low':
                pivot_lows[event['version']] = bars[index[event['pivot_date']]].low
            if event['kind'] in rise_response.ISSUED:
                origins[event['id']] = (i, event)
        for item in raw['details']['lifecycle']:
            if item['status'] in ('new', 'maintained'):
                active_days[item['id']].append(i)
        for s in row['signals']:
            if s['stage'] in ('watch', 'short_candidate') and s['status'] != 'ended':
                for identity in s['source_ids']:
                    if identity in origins:
                        observed_days[identity].append(i)
    failures, counts = [], Counter()
    for identity, (start, event) in origins.items():
        kind = event['kind']
        if kind == 'high_retry_failed':
            boundary = bars[index[event['first_peak_day']]].high * 1.01
            invalid = lambda i: bars[i].close > boundary
        elif kind == 'support_retest_short' and event['source'] == 'swing_low':
            boundary = pivot_lows[event['version']]
            invalid = lambda i: bars[i].close >= boundary
        elif kind == 'resistance_rejected' and event['source'] in ema:
            series = ema[event['source']]
            invalid = lambda i: bars[i].close > series[i]
        else:
            raise ValueError(f'미지원 실가격 원본 · {kind}')
        end = next((i for i in range(start + 1, len(bars)) if invalid(i)), len(bars))
        expected = list(range(start, end))
        counts[kind] += 1
        if active_days[identity] != expected or any(i >= end for i in observed_days[identity]):
            failures.append(dict(id=identity, expected_first=days[start],
                                 expected_release=days[end] if end < len(days) else None))
    return dict(verified_issues=dict(counts), active_origin_event_days=sum(map(len, active_days.values())),
                visible_alias_event_days=sum(map(len, observed_days.values())), failures=failures)


def conflict_details(row, close):
    signals = {s['id']: s for s in row['signals']}
    details = []
    for identity in row['decision']['event_ids']:
        signal = signals[identity]
        age = (date.fromisoformat(row['date']) - date.fromisoformat(signal['occurred_on'])).days
        assert signal['status'] in ('new', 'maintained') and (signal['status'] == 'new') == (age == 0)
        if identity in (row.get('context') or {}).get('explanations', {}).get('single_bar_ids', ()):
            reason = '당일 마감에서만 발행하는 가격 반응'
        elif signal['status'] == 'new':
            reason = '오늘 원본의 발행 조건 성립'
        else:
            stop = signal['invalidation']
            reason = f'선택일 종가 {close:g} · 해제 조건({stop}) 미충족' if stop else '선택일 원본 추적 중'
            if signal['valid_through']:
                reason += f" · {signal['valid_through']} 마감까지 유효"
        details.append(dict(id=identity, sources=signal['sources'], source_ids=signal['source_ids'],
                            stage=signal['stage'], direction=signal['direction'], status=signal['status'],
                            started=signal['occurred_on'], elapsed_bars=age, reference=signal['reference_price'],
                            invalidation=signal['invalidation'], valid_through=signal['valid_through'],
                            retest=signal['retest_on'], reason=reason))
    assert {s['direction'] for s in details} == {'long', 'short'}
    return dict(date=row['date'], close=float(close), contributors=details)


def summarize_lifetimes(frame, rows):
    groups = defaultdict(dict)
    clashes = Counter()
    oldest_rep = None
    longest_mixed = None
    for bar, row in zip(frame.itertuples(index=False), rows, strict=True):
        day = row['date']
        refs = set(row['decision']['event_ids'])
        for s in row['signals']:
            if s['stage'] not in ('watch', 'long_candidate', 'short_candidate', 'structure'):
                continue
            for source in s['sources']:
                # 공유 사건은 출처별 표 각각에 기여한다. 전체 신규 건수는 원본 ID로 별도 집계한다.
                key = (source, s['stage'], s['direction'])
                items = groups[key]
                rec = items.setdefault(s['id'], dict(id=s['id'], first=s['occurred_on'], maintained=0, new=0))
                rec['last'] = day
                rec['maintained'] += s['status'] == 'maintained'
                rec['new'] += s['status'] == 'new'
            if s['id'] in refs:
                age = (date.fromisoformat(day) - date.fromisoformat(s['occurred_on'])).days
                if oldest_rep is None or age > oldest_rep['elapsed_bars']:
                    oldest_rep = dict(date=day, elapsed_bars=age, stage=s['stage'], id=s['id'], started=s['occurred_on'],
                                      status=s['status'], direction=s['direction'], reference=s['reference_price'],
                                      invalidation=s['invalidation'], valid_through=s['valid_through'])
        if row['decision']['stage'] == 'conflict':
            conflict = conflict_details(row, bar.close)
            states = {s['status'] for s in conflict['contributors']}
            key = '+'.join(sorted(states))
            clashes[key] += 1
            if len(states) > 1:
                age = max(s['elapsed_bars'] for s in conflict['contributors'])
                if longest_mixed is None or age > longest_mixed[0]:
                    longest_mixed = (age, conflict)
    distribution = {}
    for key, by_id in sorted(groups.items()):
        events = list(by_id.values())
        lengths = sorted(e['maintained'] for e in events)
        longest = max(events, key=lambda e: (e['maintained'], e['id']))
        distribution['/'.join(key)] = dict(visible_ids=len(events), new_issues=sum(e['new'] for e in events),
            maintained_event_days=sum(lengths), median=median(lengths), p90=lengths[ceil(.9 * len(lengths)) - 1],
            max=lengths[-1], open_at_last_close=sum(e['last'] == rows[-1]['date'] for e in events), longest=longest)
    return dict(by_source_stage_direction=distribution, conflict_days_by_status=dict(clashes),
                longest_representative=oldest_rep, longest_mixed_conflict=longest_mixed[1] if longest_mixed else None)
