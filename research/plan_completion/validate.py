"""고정·최신 BTCUSDT와 합성 입력에서 통합 플래그 OFF/ON 및 PR #10의 날짜별 응답을 대조한다."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import date, timedelta
from io import BytesIO
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
BASE = 'a650f763746c81415a820f3a20d4c12b44cfa179'


def paths(repo):
    sys.path[:0] = [str(repo / 'backend'), str(repo / 'backend/tests'), str(repo)]


def timeline(frame, *switches):
    from app.services import unified_signals, dashboard
    with ExitStack() as stack:
        for flag, enabled in zip(('ENABLE_ROUNDED_STRUCTURE', 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS'), switches):
            stack.enter_context(patch.object(dashboard.feature_flags, flag, enabled))
        return unified_signals._rows(frame, (), True, drawings_recorded=False)


def baseline(frame, work):
    from research.mvp_stabilization.replay import ARCHIVE_PATHS
    # 시세만 임시 바이너리로 넘긴다. CSV 소수점 왕복으로 인한 차이를 피한다.
    frame.to_parquet(work / 'prices.parquet', index=False)
    raw = subprocess.check_output(['git', 'archive', BASE, *ARCHIVE_PATHS], cwd=ROOT)
    with tarfile.open(fileobj=BytesIO(raw)) as archive:
        archive.extractall(work, filter='data')
    result = subprocess.check_output([sys.executable, '-B', str(Path(__file__).resolve()), '--baseline'],
                                     cwd=work, encoding='utf-8')
    return json.loads(result)


def audit_events(frame, rows):
    """발행 당시의 종가·경계·기한·별도 시험봉을 원본 OHLC에서 직접 읽어 검사한다."""
    from app.services import rounded_structure
    prices = {b.open_time.date().isoformat(): b for b in frame.itertuples(index=False)}
    dates = list(prices)
    index = {day: i for i, day in enumerate(dates)}
    counts, held, deadlines, transitions = Counter(), Counter(), {}, {}
    raw_rows = rounded_structure.build_timeline(frame)
    for row, raw in zip(rows, raw_rows, strict=True):
        origins = {s['id']: s for s in raw['signals']}
        exposed = {s['rounded']['event_id'] for s in row['signals'] if s.get('rounded')}
        assert exposed == origins.keys(), (row['date'], exposed.symmetric_difference(origins))
        for event in row['signals']:
            shape = event.get('rounded')
            if not shape:
                continue
            prefix, identity = shape['pattern'], shape['event_id']
            assert identity in event['source_ids']
            day = identity.rsplit(':', 1)[-1]
            kind = identity.rsplit(':', 2)[-2]
            side = prefix == 'rounded_bottom'
            today, previous = prices[day], prices[dates[index[day] - 1]]
            start, detect = shape['started_on'], shape['detected_on']
            neck, structure = shape['boundary_price'], shape['structure_id']
            assert index[detect] - index[start] == 16
            assert neck == (prices[start].high if side else prices[start].low)
            assert shape['boundary_on'] == start and shape['detected_close'] == prices[detect].close
            assert shape['issued_close'] == today.close == origins[identity]['close']
            assert kind == origins[identity]['kind'] and day == origins[identity]['occurred_on']
            if row['date'] != day:
                assert origins[identity]['status'] == 'maintained'
                held[prefix + '/' + kind] += 1
                continue
            for phase in shape['phases']:
                assert phase['start_price'] == prices[phase['start_on']].close
                assert phase['end_price'] == prices[phase['end_on']].close
                assert index[phase['end_on']] - index[phase['start_on']] == 4
                assert isclose(phase['change_pct'], 100 * (phase['end_price'] / phase['start_price'] - 1),
                               rel_tol=1e-10, abs_tol=1e-12)
            if kind == 'watch':
                assert day == detect and shape['confirmed_on'] is None
                window = [prices[d] for d in dates[index[start]:index[detect]+1]]
                pivot = max(b.high for b in window) if not side else min(b.low for b in window)
                assert shape['extreme']['price'] == pivot
                closes = [b.close for b in window]
                flat = closes[8:13]
                trend, slow, _, turn = [p['change_pct'] * (-1 if side else 1) for p in shape['phases']]
                assert trend >= 3 - 1e-10 and turn <= -2 + 1e-10
                assert .1 - 1e-10 <= slow / trend <= .7 + 1e-10
                assert max(flat) / min(flat) <= 1.01 + 1e-10
                assert (min(flat) == min(closes)) if side else (max(flat) == max(closes))
            elif kind == 'confirmed':
                assert detect < day == shape['confirmed_on']
                assert (previous.close <= neck < today.close) if side else (previous.close >= neck > today.close)
            elif kind == 'candidate':
                touch = shape['retest_on']
                assert shape['confirmed_on'] < touch <= day
                test = prices[touch]
                assert test.low <= neck <= test.high
                if side:
                    assert touch == day and today.close >= neck
                else:
                    assert test.open <= neck and prices[dates[index[touch]-1]].close < neck
                    assert today.close < min(previous.close, neck)
            elif kind == 'expired':
                assert day > deadlines[structure]
            elif kind in ('invalidated', 'false_break'):
                assert (today.close < neck) if side else (today.close >= neck)
            elif kind == 'broken':
                extreme = shape['extreme']['price']
                assert (today.close < extreme) if side else (today.close > extreme)
            else:
                raise AssertionError(kind)
            if kind in ('watch', 'confirmed', 'candidate'):
                expected = date.fromisoformat(day) + timedelta(days=12 if kind == 'watch' else 8)
                assert origins[identity]['valid_through'] == expected.isoformat()
                deadlines[structure] = expected.isoformat()
            counts[prefix + '/' + kind] += 1
            transitions.setdefault(day, []).append(prefix + '/' + kind)
    return dict(issues=dict(counts), maintained_rows=dict(held), issue_dates=transitions)


def check_case(frame, base_hashes=None):
    from research.mvp_stabilization.replay_checks import date_spans, digest, summarize
    off = timeline(frame, False, False)
    rounded_only = timeline(frame, True, False)
    on = timeline(frame, True, True)
    days = {r['date'] for r in on}
    assert len(on) == len(days) == len(frame)
    if base_hashes is not None:
        assert base_hashes.keys() == days
    regress = ([r['date'] for r in off if digest(r) != base_hashes[r['date']]] if base_hashes is not None else [])
    changed = {key: [] for key in ('representative', 'headline', 'sources', 'explanation', 'market_label')}
    for old, mid, new in zip(off, rounded_only, on, strict=True):
        assert old['date'] == mid['date'] == new['date']
        assert mid['decision'] == new['decision'] and mid['signals'] == new['signals']
        if old['decision'] != new['decision']:
            changed['representative'].append(new['date'])
        if any(old['decision'][k] != new['decision'][k] for k in ('stage', 'direction', 'label')):
            changed['headline'].append(new['date'])
        if old['signals'] != new['signals']:
            changed['sources'].append(new['date'])
        if mid['context'] != new['context'] or mid['market'] != new['market'] or mid['cautions'] != new['cautions']:
            changed['explanation'].append(new['date'])
        if mid['market']['label'] != new['market']['label']:
            changed['market_label'].append(new['date'])
    assert not regress, f'OFF 응답 변경일 {regress}'
    results = summarize(on, days)
    for key, count in results['checks'].items():
        if key != 'missing_price':  # 고정 가격을 원래 발행하지 않는 시장 관찰은 기존 보고서에서도 따로 집계한다.
            assert count == 0, (key, results['check_dates'][key] if count else None)
    return dict(bars=len(frame), first=off[0]['date'], last=off[-1]['date'],
                baseline_off_changed=regress if base_hashes is not None else None,
                decisions=results['decision_days'], candidates=results['candidates'], integrity=results['checks'],
                missing_fixed_prices=results['missing_representative_prices'], rounded=audit_events(frame, on),
                changed={k: dict(days=len(v), ranges=date_spans(v)) for k, v in changed.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=('fixed', 'latest', 'synthetic'), default='fixed')
    parser.add_argument('--save', action='store_true', help='이 디렉터리에 공개용 집계 JSON 저장')
    parser.add_argument('--baseline', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.baseline:
        paths(Path.cwd())
        import pandas as pd
        from hashlib import sha256
        rows = timeline(pd.read_parquet('prices.parquet'))
        print(json.dumps({r['date']: sha256(json.dumps(r, sort_keys=True, separators=(',', ':'),
                                                       ensure_ascii=False, allow_nan=False).encode()).hexdigest() for r in rows}))
        return
    paths(ROOT)
    report = dict(baseline=BASE, source=args.source)
    if args.source == 'synthetic':
        from rounded_examples import frame_for
        for pattern in ('rounded_bottom', 'rounded_top'):
            report[pattern] = check_case(frame_for(pattern))
            assert report[pattern]['rounded']['issues'].get(pattern + '/candidate') == 1
    else:
        from research.mvp_stabilization.live_check import load_prices, validate
        frame, stats = load_prices(args.source)
        validate(stats, latest=args.source == 'latest')
        with TemporaryDirectory(prefix='ccx-plan-base-') as folder:
            before = baseline(frame, Path(folder))
        report.update(price_data=stats, result=check_case(frame, before))
    output = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.save:
        Path(__file__).with_name(args.source + '.json').write_text(output, encoding='utf-8')
    else:
        print(output)


if __name__ == '__main__':
    main()
