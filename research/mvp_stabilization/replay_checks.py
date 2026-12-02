"""개인 좌표·사건 ID를 출력하지 않고, 일봉별 단계·원본 연결·후보 생애주기를 센다."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from hashlib import sha256
import json
import math


CANDIDATES = {'long_candidate', 'short_candidate'}
DIRECTIONAL = {'watch', 'structure', *CANDIDATES}
STAGES = ('watch', 'structure', 'long_candidate', 'short_candidate', 'long_exit', 'invalidated',
          'expired', 'conflict', 'unknown', 'none')
PROBLEMS = ('duplicate_id', 'duplicate_alias', 'duplicate_representative', 'missing_representative',
            'missing_source', 'missing_or_future_event_date', 'missing_price', 'missing_candidate_or_structure_price', 'invalid_price',
            'reappeared_ended_candidate', 'candidate_republished', 'invalid_conflict', 'missed_conflict')


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
    return sha256(raw).hexdigest()


def dated_hashes(rows):
    days = {}
    for r in rows:
        hashes = {key: digest(r[key]) for key in ('decision', 'signals', 'context', 'market', 'warnings', 'cautions')}
        hashes['signal_identity_and_lifecycle'] = digest([
            {k: v for k, v in s.items() if k not in ('reference_price', 'invalidation', 'evidence')} for s in r['signals']])
        hashes['signal_reference_price'] = digest([s['reference_price'] for s in r['signals']])
        hashes['signal_invalidation_display'] = digest([s['invalidation'] for s in r['signals']])
        hashes['signal_evidence'] = digest([s['evidence'] for s in r['signals']])
        days[r['date']] = hashes
    return days


def _date_known(value, today):
    try:
        return date.fromisoformat(value) <= date.fromisoformat(today)
    except (TypeError, ValueError):
        return False


def summarize(rows, selected):
    # 구간의 시작에서 활성 후보의 출처·종료 이력을 잃지 않도록 전체를 진행하면서 선택일만 집계한다.
    stages, groups, new, maintained, maintained_days = Counter(), Counter(), Counter(), Counter(), Counter()
    first_events, published = set(), set()
    alias_to_candidates, closed = defaultdict(set), set()
    problems, examples = Counter(), defaultdict(set)
    price_missing_by_source = Counter()
    days = warnings = 0
    for row in rows:
        day, signals, dec = row['date'], row['signals'], row['decision']
        include = day in selected

        def issue(name, count=1):
            if include and count:
                problems[name] += count
                examples[name].add(day)

        ids = [s['id'] for s in signals]
        issue('duplicate_id', len(ids) - len(set(ids)))
        # 서로 다른 단계 사이의 경위(related_ids)는 같은 사건 강조의 중복 기준에 쓰지 않는다.
        aliases = [v for s in signals for v in set(s['source_ids'])]
        issue('duplicate_alias', len(aliases) - len(set(aliases)))
        refs = dec['event_ids']
        issue('duplicate_representative', len(refs) - len(set(refs)))
        issue('missing_representative', len(set(refs) - set(ids)) + int(not refs and dec['stage'] not in ('unknown', 'none')))
        active = [s for s in signals if s['stage'] in DIRECTIONAL and s['direction'] in ('long', 'short') and s['status'] != 'ended']
        opposite = {s['direction'] for s in active} == {'long', 'short'}
        if dec['stage'] == 'conflict':
            issue('invalid_conflict', int(not opposite or dec['direction'] != 'neutral' or set(refs) != {s['id'] for s in active}))
        elif dec['stage'] != 'unknown':
            issue('missed_conflict', int(opposite))
        if include:
            days += 1
            warnings += int(bool(row['warnings']))
            stages[dec['stage']] += 1

        candidates = [s for s in signals if s['stage'] in CANDIDATES and s['status'] != 'ended']
        for s in candidates:
            for alias in s['source_ids']:
                alias_to_candidates[alias].add(s['id'])
        for s in signals:
            if s['status'] == 'ended' and s['stage'] in ('expired', 'invalidated'):
                for alias in [*s['source_ids'], *s['related_ids']]:
                    closed.update(alias_to_candidates.get(alias, ()))

        maintained_today = set()
        for s in signals:
            identity, stage, side = s['id'], s['stage'], s['direction']
            issue('missing_source', int(not identity or identity not in s['source_ids'] or not s['sources']))
            issue('missing_or_future_event_date', int(not _date_known(s['occurred_on'], day)))
            if identity in refs:
                price = s['reference_price']
                if price is None:
                    issue('missing_price')
                    if stage in (*CANDIDATES, 'structure'):
                        issue('missing_candidate_or_structure_price')
                    if include:
                        price_missing_by_source['+'.join(s['sources']) + '/' + stage] += 1
                elif not math.isfinite(price) or price <= 0:
                    issue('invalid_price')
            if include:
                groups[f'{stage}/{side}/{s["status"]}'] += 1
                if s['status'] == 'new' or s['status'] == 'ended':
                    first_events.add((identity, stage, side))
            if stage not in CANDIDATES:
                continue
            issue('reappeared_ended_candidate', int(any(closed & alias_to_candidates[a] for a in s['source_ids'])))
            if s['status'] == 'new':
                issue('candidate_republished', int(identity in published))
                if include and identity not in published:
                    new[side] += 1
                published.add(identity)
            elif s['status'] == 'maintained' and include:
                maintained[side] += 1
                maintained_today.add(side)
        maintained_days.update(maintained_today)
    return dict(days=days, first=min(selected, default=None), last=max(selected, default=None),
                decision_days={stage: stages[stage] for stage in STAGES}, warning_days=warnings,
                signal_rows_by_stage_direction_status=dict(sorted(groups.items())),
                unique_event_issues=dict(sorted(Counter(f'{stage}/{side}' for _, stage, side in first_events).items())),
                candidates={side: dict(first_issues=new[side], maintained_rows=maintained[side],
                                       maintained_days=maintained_days[side]) for side in ('long', 'short')},
                checks={name: problems[name] for name in PROBLEMS},
                missing_representative_prices=dict(sorted(price_missing_by_source.items())),
                check_dates={k: sorted(v) for k, v in sorted(examples.items())})


def prefix_lengths(rows, *, exhaustive=False):
    """각 대표 단계·방향에 들어선 최초·최종 전환, 원본별 주요 발행일과 양 끝을 선택한다."""
    if not rows:
        return []
    entries, first_issues, all_changes = defaultdict(list), {}, set()
    previous = None
    for n, row in enumerate(rows, 1):
        state = (row['decision']['stage'], row['decision']['direction'])
        if state != previous:
            entries[state].append(n)
            all_changes.add(n)
        previous = state
        for s in row['signals']:
            if s['stage'] != 'none' and s['status'] in ('new', 'ended'):
                for source in s['sources']:
                    first_issues.setdefault((source, s['stage'], s['direction']), n)
    chosen = {1, len(rows), *first_issues.values()}
    for occurrences in entries.values():
        chosen.update((occurrences[0], occurrences[-1]))
    if exhaustive:
        chosen.update(all_changes)
    return sorted(chosen)


def class_totals(by_case):
    """C의 겹치는 달력 날짜는 시나리오별 관찰이므로 다른 사례의 유지일과 합산한다."""
    result = {}
    for tag in ('A', 'B', 'C'):
        members = [case[tag] for case in by_case.values() if tag in case]
        def total(field):
            keys = sorted(set().union(*(s[field] for s in members)))
            return {k: sum(s[field].get(k, 0) for s in members) for k in keys}
        candidates = {side: {k: sum(s['candidates'][side][k] for s in members)
                             for k in ('first_issues', 'maintained_rows', 'maintained_days')}
                      for side in ('long', 'short')}
        result[tag] = dict(cases=sum(bool(s['days']) for s in members), days=sum(s['days'] for s in members),
                           warning_days=sum(s['warning_days'] for s in members), candidates=candidates,
                           **{field: total(field) for field in ('decision_days', 'unique_event_issues',
                              'signal_rows_by_stage_direction_status', 'checks', 'missing_representative_prices')})
    return result


def date_spans(days):
    """공개 결과의 변경일을 양 끝 포함 범위로 줄인다. 건너뛴 날은 합치지 않는다."""
    spans = []
    for value in sorted(set(days)):
        day = date.fromisoformat(value)
        if spans and day == spans[-1][1] + timedelta(days=1):
            spans[-1][1] = day
        else:
            spans.append([day, day])
    return [str(start) if start == end else f'{start}..{end}' for start, end in spans]


def public_report(full):
    report = dict(baseline=full['baseline'], classes=full['classes'], totals=full['totals'], history=full['history'], cases={})
    if 'A_status' in full:
        report['A_status'] = full['A_status']
    for case, item in full['cases'].items():
        row = dict(groups={tag: dict(days=result['days'], first=result['first'], last=result['last'])
                           for tag, result in item['groups'].items()}, prefix=item['prefix'], future=item['future'],
                   ohlc=item.get('ohlc', {}))
        if case in full.get('comparison', {}):
            comparison = full['comparison'][case]
            if comparison.get('status') == 'input_mismatch':
                row['comparison'] = comparison
                report['cases'][case] = row
                continue
            row['before_after'] = {tag: {metric: [comparison['before'][tag][metric], after[metric]] for metric in (
                'decision_days', 'candidates', 'checks') if comparison['before'][tag][metric] != after[metric]}
                for tag, after in comparison['after'].items()}
            row['changed_dates_inclusive'] = {field: dict(days=len(days), ranges=date_spans(days))
                                               for field, days in comparison['changed_dates'].items()}
        report['cases'][case] = row
    return report
