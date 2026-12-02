"""PR #11의 통합 판단과 수정본을 동일한 BTCUSDT 입력으로 재생해 결과·기한·출처를 비교한다."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from research.mvp_stabilization.replay import ARCHIVE_PATHS
from research.mvp_stabilization.replay_checks import date_spans, digest, summarize
from research.plan_completion.validate import ROOT, paths
from research.integration_audit.lifetimes import conflict_details, price_lifetimes, summarize_lifetimes
from research.integration_audit.rounded import audit as audit_rounded


BASE = '58710b81768524c3ab60650c581fc08b3ba48d26'
HERE = Path(__file__).resolve().parent


def fingerprint(frame):
    """정렬된 UTC 시각(나노초 2개) 및 OHLCV(float64 5개)의 big-endian 바이트열."""
    hasher = sha256()
    for b in frame.itertuples(index=False):
        hasher.update(struct.pack('>qq5d', b.open_time.value, b.close_time.value, b.open, b.high, b.low, b.close, b.volume))
    return hasher.hexdigest()


def baseline(frame, work, versions=()):
    if not (work / 'backend').exists():
        with tarfile.open(fileobj=BytesIO(subprocess.check_output(['git', 'archive', BASE, *ARCHIVE_PATHS], cwd=ROOT))) as archive:
            archive.extractall(work, filter='data')
    frame.to_parquet(work / 'input.parquet', index=False)
    (work / 'versions.json').write_text(json.dumps(versions), encoding='utf-8')
    # Git 기준 소스만 새 인터프리터에서 로드한다. 두 실행에는 똑같은 실수 비트·시각을 전달한다.
    code = """from pathlib import Path
import json, sys
sys.path[:0] = ['backend', 'backend/tests']
import pandas as pd
from app.services import dashboard, unified_signals
flags = dashboard.feature_flags
flags.ENABLE_UNIFIED_SIGNALS = flags.ENABLE_ROUNDED_STRUCTURE = flags.ENABLE_SIGNAL_CONTEXT_EXPLANATIONS = True
flags.ENABLE_BREAKOUT_RETEST = True
versions = json.loads(Path('versions.json').read_text(encoding='utf-8'))
rows = unified_signals._rows(pd.read_parquet('input.parquet'), versions, True, drawings_recorded=bool(versions))
Path('before.json').write_text(json.dumps(rows, ensure_ascii=False, allow_nan=False), encoding='utf-8')
"""
    subprocess.run([sys.executable, '-B', '-c', code], cwd=work, check=True)
    return json.loads((work / 'before.json').read_text(encoding='utf-8'))


def compared(old_rows, new_rows):
    attributes = dict(identity=('id', 'source_ids', 'related_ids', 'sources'), lifecycle=('stage', 'direction', 'status'),
                      price=('reference_price', 'invalidation'), dates=('occurred_on', 'retest_on'), deadline=('valid_through',))
    changes = {key: [] for key in (*attributes, 'decision', 'warnings', 'cautions', 'market', 'context',
                                    'signal_evidence', 'single_bar')}
    decisions, daily_stages = [], {}
    for old, new in zip(old_rows, new_rows, strict=True):
        day = new['date']
        assert day == old['date']
        for key in ('decision', 'warnings', 'cautions', 'market', 'context'):
            if old[key] != new[key]:
                changes[key].append(day)
        if old['decision'] != new['decision']:
            decisions.append(dict(date=day, before=old['decision'], after=new['decision']))
        for key, fields in {**attributes, 'signal_evidence': ('evidence',)}.items():
            def project(row):
                return {s['id']: [s.get(k) for k in fields] for s in row['signals']}
            if project(old) != project(new):
                changes[key].append(day)
        if (old['context'] or {}).get('explanations', {}).get('single_bar_ids', []) != (
                new['context'] or {}).get('explanations', {}).get('single_bar_ids', []):
            changes['single_bar'].append(day)
    for name, rows in [('before', old_rows), ('after', new_rows)]:
        sums = summarize(rows, {r['date'] for r in rows})
        daily_stages[name] = {k: sums[k] for k in ('candidates', 'decision_days', 'unique_event_issues',
                                                  'signal_rows_by_stage_direction_status', 'checks')}
    return dict(counts=daily_stages, changed={k: dict(days=len(d), spans=date_spans(d)) for k, d in changes.items()},
                decision_changes=decisions)


def current(frame, versions=()):
    from app.services import dashboard, unified_signals
    from unittest.mock import patch
    with patch.multiple(dashboard.feature_flags, ENABLE_UNIFIED_SIGNALS=True, ENABLE_BREAKOUT_RETEST=True,
                        ENABLE_SIGNAL_CONTEXT_EXPLANATIONS=True, ENABLE_ROUNDED_STRUCTURE=True):
        return unified_signals._rows(frame, versions, True, drawings_recorded=bool(versions))


def metadata(frame):
    return dict(first=str(frame.open_time.iloc[0].date()), last=str(frame.open_time.iloc[-1].date()),
                bars=len(frame), utc_ohlcv_sha256=fingerprint(frame))


def audit_source(frame):
    from app.services import dashboard
    from unittest.mock import patch
    from research.mvp_stabilization.ohlc_audit import audit_timeline
    rows = current(frame)
    with TemporaryDirectory(prefix='ccx-audit-base-') as folder:
        before = baseline(frame, Path(folder))
    with patch.object(dashboard.feature_flags, 'ENABLE_ROUNDED_STRUCTURE', True):
        ohlc = audit_timeline(frame, rows, ())
    return dict(input=metadata(frame), before_after=compared(before, rows), ohlc=ohlc, long_running_origins=price_lifetimes(frame, rows),
                lifetimes=summarize_lifetimes(frame, rows), rounded=audit_rounded(frame))


def synthetic_inputs():
    from research.integration_audit.browser_cases import scenario_inputs
    from research.rise_response.validation import line
    from app.services import rapid_drop_support_history as journal
    from rounded_examples import frame_for
    import pandas as pd
    examples = list(scenario_inputs())
    for pattern, price in [('rounded_bottom', 111.), ('rounded_top', 109.)]:
        examples.append((pattern, frame_for(pattern), [line(7, price)], {}))
    report = {}
    with TemporaryDirectory(prefix='ccx-synthetic-audit-') as folder:
        work = Path(folder)
        for name, frame, drawings, _ in examples:
            frame = frame.assign(close_time=frame.open_time + pd.Timedelta(days=1, milliseconds=-1))
            journal_copy = work / (name + '.jsonl')
            if drawings:
                journal.record_snapshot(drawings, observed_at=frame.open_time.iloc[0].to_pydatetime(), path=journal_copy)
            versions = journal.load_drawing_versions(as_of=frame.open_time.iloc[-1].date(), path=journal_copy)['versions']
            after = current(frame, versions)
            delta = compared(baseline(frame, work, versions), after)
            report[name] = dict(input=metadata(frame), synthetic_versions=len(versions), version_hash=digest(versions),
                                changes={k: v for k, v in delta['changed'].items() if v['days']},
                                decision_changes=delta['decision_changes'],
                                lifecycle_counts_equal=delta['counts']['before'] == delta['counts']['after'])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--through', type=str, help='양쪽 입력을 지정한 UTC 마감일까지 재생')
    parser.add_argument('--conflict-date', help='해당 최신 입력 충돌일의 양쪽 원본 전체 출력')
    parser.add_argument('--save', action='store_true', help='이 디렉터리의 report.json에 개인 이력을 제외한 결과 저장')
    args = parser.parse_args()
    paths(ROOT)
    from research.mvp_stabilization.live_check import load_prices, validate
    from app.services import rapid_drop_signals
    from dataclasses import asdict
    import pandas as pd
    report = dict(baseline=BASE, tested_commit=subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip(),
                  flags=dict(unified=True, rounded=True, explanations=True, breakout_history=True),
                  config=asdict(rapid_drop_signals.config()), drawings='B · 과거 도형 이력 미확인, 수동 버전 0개')
    frames = {}
    for source in ('fixed', 'latest'):
        frame, stats = load_prices(source)
        validate(stats, latest=source == 'latest')
        if args.through:
            through = pd.Timestamp(args.through, tz='UTC')
            if through > frame.open_time.max() and source == 'latest':
                parser.error('요청일의 마감 시세가 없습니다.')
            frame = frame.loc[frame.open_time <= through]
        if frame.empty:
            parser.error('요청 기간에 마감 시세가 없습니다.')
        frames[source] = frame
        if args.conflict_date:
            if source == 'latest':
                for row, bar in zip(current(frame), frame.itertuples(index=False), strict=True):
                    if row['date'] == args.conflict_date:
                        details = (conflict_details(row, bar.close) if row['decision']['stage'] == 'conflict'
                                   else dict(date=row['date'], decision=row['decision']))
                        print(json.dumps(details, ensure_ascii=False, indent=2))
                        return
                parser.error('입력 범위 밖의 날짜입니다.')
            continue
        result = audit_source(frame)
        result['checked_at'] = stats['checked_at']
        if source == 'fixed':
            # 두 입력이 겹치므로 실제 OHLC 예시는 최신 입력에서 방향별 5개만 공개한다.
            for direction in result['rounded']['directions'].values():
                direction.pop('nearest')
        report[source] = result
    shared = frames['fixed'].open_time[frames['fixed'].open_time.isin(frames['latest'].open_time)]
    common = {k: f[f.open_time.isin(shared)] for k, f in frames.items()}
    report['overlap'] = {k: metadata(f) for k, f in common.items()}
    # CSV와 거래소 응답 값에 마지막 소수점 차이가 있을 수 있어 날짜 겹침과 바이트 일치를 따로 기록한다.
    report['overlap']['equal_hash'] = fingerprint(common['fixed']) == fingerprint(common['latest'])
    fields = ['open', 'high', 'low', 'close', 'volume']
    left, right = (f.set_index('open_time')[fields] for f in (common['fixed'], common['latest']))
    differences = (left - right).abs()
    report['overlap']['ohlcv_different_days'] = int(differences.gt(0).any(axis=1).sum())
    report['overlap']['max_absolute_by_field'] = differences.max().to_dict()
    report['synthetic'] = synthetic_inputs()
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if args.save:
        (HERE / 'report.json').write_text(text, encoding='utf-8')
    else:
        print(text)
    for source in frames:
        record = report[source]
        checks = record['before_after']['counts']['after']['checks']
        if record['ohlc']['failures'] or record['long_running_origins']['failures'] or record['rounded']['mismatch_count'] or any(
                n for k, n in checks.items() if k != 'missing_price'):
            raise SystemExit(f'{source}에서 원본 또는 생애주기 검사 실패')


if __name__ == '__main__':
    main()
