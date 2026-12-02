"""고정 BTCUSDT 일봉과 독립 합성 입력을 재생한다. 전·후 비교에는 행별 해시와 집계만 저장한다."""
from argparse import ArgumentParser
from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

if __package__:
    from .replay_checks import class_totals, dated_hashes, digest, prefix_lengths, public_report, summarize
else:
    from replay_checks import class_totals, dated_hashes, digest, prefix_lengths, public_report, summarize


ROOT = Path(__file__).resolve().parents[2]
BASE = 'bfbaec6'
ARCHIVE_PATHS = ['backend/app', 'backend/tests', 'research/ccx_rapid_drop/rapid_drop.py',
                 'research/ccx_rapid_drop/example_config.json']


@dataclass
class Case:
    name: str
    frame: object
    # 같은 조회일을 전달하면 본 실행과 접두 재생이 각각 당시 관찰 가능한 버전만 받는다.
    history: object
    synthetic: bool = False

    def rows(self, frame):
        from app.services import unified_signals
        versions, started = self.history(frame.open_time.iloc[-1].date().isoformat())
        return unified_signals._rows(frame, versions, True, recorded_from=started, drawings_recorded=bool(started))


def cases(history_copy):
    import golden_support
    from app.services import rapid_drop_support_history as journal
    from test_double_top import bars, LIFECYCLE as TOP, HOLD, MANUAL
    from test_rapid_drop_signals import synthetic_frame, DOJI, BOUNCE, HAMMER
    from triple_examples import frame_for, horizontal, LIFECYCLE
    from unified_examples import opposite_candidates

    def observed(day):
        record = journal.load_drawing_versions(as_of=day, path=history_copy)
        started = record.get('recording_started_at')
        return record['versions'], started[:10] if started else None

    yield Case('BTCUSDT_1D', golden_support.load_daily_df(), observed)

    def artificial(name, frame, versions):
        def known(day):
            return [v for v in versions if v['known_from'] <= day], frame.open_time.iloc[0].date().isoformat()
        return Case(name, frame, known, True)

    prices = LIFECYCLE.copy()
    prices[5] = (106., 113.5, 104., 108.)
    for pattern, level in [('triple_bottom', 113.5), ('triple_top', 96.5)]:
        yield artificial(pattern, frame_for(pattern, prices), [horizontal(level)])
    yield artificial('opposite_candidates', *opposite_candidates())
    yield artificial('draw_expiry', bars(TOP[:13] + [HOLD] * 12), [MANUAL])
    yield artificial('drawing_ended', bars(TOP[:13] + [HOLD] * 3), [dict(MANUAL, through='2022-01-14')])
    yield artificial('rapid_drop', synthetic_frame(DOJI, BOUNCE, HAMMER),
                     [dict(horizontal(96.), kind='zone', top=98.)])


def partitions(case, rows, started, versions, history_state):
    dates = {r['date'] for r in rows}
    if case.synthetic:
        return {'C': dates}, {}
    recorded = {day for day in dates if started and day >= started}
    actual = {day for day in recorded if any(v['known_from'] <= day <= v['through'] for v in versions)}
    unreadable = history_state == 'unreadable'
    coverage = dict(recorded_with_applicable_geometry=len(actual),
                    recorded_without_applicable_geometry=len(recorded - actual),
                    unrecorded=0 if unreadable else len(dates - recorded),
                    unreadable=len(dates) if unreadable else 0)
    return {'A': actual, 'B': dates - actual}, coverage


def future_checks(case, rows):
    import pandas as pd
    from app.services import rapid_drop_support_history as journal, unified_signals
    frame = case.frame
    end = rows[-1]['date']
    prices = ['open', 'high', 'low', 'close']
    extra = frame.iloc[[-1] * 3].astype({key: float for key in prices}).reset_index(drop=True)
    for i, factor in enumerate((0.75, 1.3, 0.92)):
        for key in ('open_time', 'close_time'):
            if key in extra:
                extra.loc[i, key] += pd.Timedelta(days=i+1)
        extra.loc[i, prices] = extra.loc[i, prices].astype(float) * factor
    expanded = pd.concat([frame, extra], ignore_index=True)
    first_future = extra.open_time.iloc[0].date().isoformat()
    last = extra.open_time.iloc[-1].date().isoformat()
    versions, started = case.history(end)
    # 옛 봉을 가리키는 앵커를 실제로 뒤늦게 등록한다. 당시 존재하던 A 도형과 출처를 섞어 집계하지 않는다.
    late = dict(line_type='trend', id='validation-late-drawing', time1=rows[0]['date'], time2=rows[1]['date'],
                price1=float(frame.close.iloc[0]), price2=float(frame.close.iloc[1]))
    with TemporaryDirectory(prefix='ccx-mvp-late-') as work:
        isolated = Path(work) / 'synthetic.jsonl'
        journal.record_snapshot([late], observed_at=extra.open_time.iloc[0].to_pydatetime(), path=isolated)
        early = journal.load_drawing_versions(as_of=end, path=isolated)
        registered = journal.load_drawing_versions(as_of=last, path=isolated)['versions']
        if early['versions'] or len(registered) != 1 or registered[0]['known_from'] != first_future:
            raise ValueError('후등록 검증용 도형이 등록 전 날짜에 노출됐습니다.')

    def changed(input_frame, shapes, since):
        timeline = unified_signals._rows(input_frame, shapes, True, recorded_from=since, drawings_recorded=bool(since))
        return [r['date'] for r, replayed in zip(rows, timeline[:len(rows)], strict=True) if r != replayed]
    return dict(appended_bars=len(extra), later_drawings=len(registered), future_bars_changed_dates=changed(expanded, versions, started),
                later_drawing_changed_dates=changed(frame, [*versions, *registered], started or first_future),
                combined_changed_dates=changed(expanded, [*versions, *registered], started or first_future))


def compare_prefixes(case, rows, all_transitions):
    chosen = list(range(1, len(rows) + 1)) if case.synthetic else prefix_lengths(rows, exhaustive=all_transitions)
    changed, compared = set(), 0
    for length in chosen:
        prefix = case.rows(case.frame.iloc[:length])
        for original, replayed in zip(rows[:length], prefix, strict=True):
            compared += 1
            if original != replayed:
                changed.add(original['date'])
    return dict(end_dates=[rows[n-1]['date'] for n in chosen], compared_rows=compared, changed_dates=sorted(changed))


def read_safe_copy(source, copy):
    # 원본 dir에 판독 잠금조차 만들지 않는다. 잠금이 보이거나 내용이 변하면 실행을 중단한다.
    lock = source.with_name(source.name + '.lock')
    if lock.exists():
        raise RuntimeError('도형 이력 잠금이 있어 일관된 사본을 확인할 수 없습니다.')
    try:
        raw = source.read_bytes()
    except FileNotFoundError:
        return 'absent'
    copy.write_bytes(raw)
    if lock.exists() or source.read_bytes() != raw or copy.read_bytes() != raw:
        raise RuntimeError('복사 전후 도형 이력이 일치하지 않습니다.')
    return 'readable'


def history_state(source, copy):
    from app.services import rapid_drop_support_history as journal
    try:
        state = read_safe_copy(source, copy)
        if state == 'readable':
            # 범위 밖의 손상 기록도 감지한다. 원본에 잠금을 만들지 않는다.
            journal.load_drawing_versions(as_of='2026-10-28', path=copy)
        return copy, state, None
    except (OSError, ValueError, RuntimeError) as exc:
        # 예외 문자열에 개인 경로·좌표가 포함될 수 있다. 공개 가능한 사유만 구분한다.
        if isinstance(exc, PermissionError):
            reason = '원본 이력 또는 사본에 대한 읽기 권한 부족'
        elif isinstance(exc, RuntimeError):
            reason = '이력 잠금 또는 복사 도중 원본 변경'
        elif isinstance(exc, journal.SupportHistoryError):
            reason = '이력 형식·해시 또는 잠금 확인 실패'
        else:
            reason = '이력 파일 읽기 오류'
        return copy.with_name('unavailable.jsonl'), 'unreadable', reason


def change_report(before, after):
    diff = {}
    if before.keys() != after.keys():
        raise ValueError('비교할 사례 구성이 다릅니다.')
    for name, new in after.items():
        old = before[name]
        if old['inputs'] != new['inputs']:
            # 도형 이력이 중간에 잠기거나 교체돼도 별도 가격 재생과 독립 합성 비교는 보존한다.
            diff[name] = dict(status='input_mismatch', reason='전후 입력 또는 이력 가용성이 달라 비교할 수 없습니다.')
            continue
        changed = {}
        for key in next(iter(new['hashes'].values())):
            changed[key] = [day for day in new['hashes'] if old['hashes'][day][key] != new['hashes'][day][key]]
        diff[name] = dict(before=old['counts'], after=new['counts'], changed_dates=changed)
    return diff


def run(args, history_copy, state):
    results, snapshots = {}, {}
    for case in cases(history_copy):
        rows = case.rows(case.frame)
        versions, started = case.history(rows[-1]['date'])
        tags, coverage = partitions(case, rows, started, versions, state)
        if [r['date'] for r in rows] != [t.date().isoformat() for t in case.frame.open_time]:
            raise ValueError('출력 날짜와 고정 입력이 다릅니다.')
        counts = {tag: summarize(rows, days) for tag, days in tags.items()}
        inputs = digest([case.frame.to_csv(index=False), started, versions, coverage])
        snapshots[case.name] = dict(hashes=dated_hashes(rows), counts=counts, inputs=inputs)
        if args.snapshot:
            continue
        item = dict(groups=counts, history_coverage=coverage)
        item['prefix'] = compare_prefixes(case, rows, args.all_transitions)
        item['future'] = future_checks(case, rows)
        if not args.skip_ohlc:
            if __package__:
                from .ohlc_audit import audit_timeline
            else:
                from ohlc_audit import audit_timeline
            # 전체 실가격의 OHLC 감사도 A·B를 섞지 않는다. 과거 가격은 원래 인덱스로 확인한다.
            item['ohlc'] = {tag: audit_timeline(case.frame, [r for r in rows if r['date'] in days], versions)
                            for tag, days in tags.items() if days}
        results[case.name] = item
        print(f'{case.name} · {len(rows)}봉 재생 완료', file=sys.stderr, flush=True)
    return snapshots, results


def write_json(path, value):
    if path.suffix.lower() != '.json':
        raise ValueError('출력 경로에는 .json 파일을 지정하세요.')
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def check_paths(parser, args, history):
    outputs = [p for p in (args.capture_base, args.output, args.report) if p is not None]
    data_root = Path(os.environ.get('CCX_PERSONAL_DATA_DIR', ROOT/'data'))
    protected = [history]
    for directory in {data_root, ROOT/'data'}:
        protected.extend(directory / name for name in
                         ('rapid_drop_support_versions.jsonl', 'merged/manual_lines.db', 'trades.db'))
    if args.compare:
        protected.append(args.compare)
    for out in outputs:
        if out.suffix.lower() != '.json':
            parser.error('결과는 .json 파일로 저장해야 합니다.')
        for other in protected:
            if out.resolve() == other.resolve() or (out.exists() and other.exists() and out.samefile(other)):
                parser.error('도형 이력·개인 DB·기준 입력과 출력 또는 서로 다른 출력에 같은 파일을 지정할 수 없습니다.')
        protected.append(out)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--history', type=Path, help='원본 JSONL의 읽기 전용 사본으로 재생')
    p.add_argument('--capture-base', type=Path, help='기준 Git 커밋으로 전후 비교용 JSON 생성')
    p.add_argument('--compare', type=Path, help='같은 입력으로 --capture-base한 JSON')
    p.add_argument('--output', type=Path, help='공개 가능한 집계 JSON')
    p.add_argument('--report', type=Path, help='변경일을 양 끝 포함 범위로 요약한 공유용 기술 검증 결과')
    p.add_argument('--all-transitions', action='store_true', help='대표 방향·단계의 모든 전환일 접두 검사')
    p.add_argument('--snapshot', action='store_true', help='기준 스냅숏을 생성하는 내부 실행')
    p.add_argument('--skip-ohlc', action='store_true', help='OHLC 독립 검사 없이 집계만 디버그')
    args = p.parse_args()
    data_root = Path(os.environ.get('CCX_PERSONAL_DATA_DIR', ROOT/'data'))
    history = args.history or Path(os.environ.get('CCX_RAPID_DROP_SUPPORT_HISTORY') or data_root/'rapid_drop_support_versions.jsonl')
    check_paths(p, args, history)
    if args.capture_base:
        paths = subprocess.check_output(['git', 'archive', BASE, *ARCHIVE_PATHS], cwd=ROOT)
        with TemporaryDirectory(prefix='ccx-mvp-base-') as work:
            with tarfile.open(fileobj=BytesIO(paths)) as archive:
                archive.extractall(work, filter='data')
            cmd = [sys.executable, '-B', str(Path(__file__).resolve()), '--snapshot', '--output',
                   str(args.capture_base.resolve())]
            if args.history:
                cmd.extend(['--history', str(args.history.resolve())])
            subprocess.run(cmd, cwd=work, check=True)
        return
    repo = Path.cwd() if args.snapshot else ROOT
    sys.path[:0] = [str(repo / 'backend'), str(repo / 'backend/tests'), str(repo)]
    with TemporaryDirectory(prefix='ccx-mvp-replay-') as work:
        copy, state, issue = history_state(history, Path(work) / 'history.jsonl')
        snapshots, results = run(args, copy, state)
    if args.snapshot:
        write_json(args.output, snapshots)
        return
    totals = class_totals({name: item['groups'] for name, item in results.items()})
    result = dict(baseline=BASE, classes=dict(A='실제 시세·당시 관찰된 도형 이력', B='실제 시세·당시 도형 이력 미확인',
                                                  C='합성 시세·합성 도형'), totals=totals, cases=results)
    if not results['BTCUSDT_1D']['groups']['A']['days']:
        result['A_status'] = '자료 부족 · 고정 구간에 당시 적용 가능했던 실제 수동 도형을 확인할 수 없습니다.'
    result['history'] = dict(state=state, error=issue, coverage=results['BTCUSDT_1D']['history_coverage'])
    if issue:
        result['history']['interpretation'] = '실제 앱은 이력 읽기 실패 시 판단 보류를 반환한다. B는 도형을 제외한 별도 가격 재생이다.'
    if args.compare:
        result['comparison'] = change_report(json.loads(args.compare.read_text(encoding='utf-8')), snapshots)
    if args.report:
        write_json(args.report, public_report(result))
    if args.output:
        write_json(args.output, result)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    incomparable = any(c.get('status') == 'input_mismatch' for c in result.get('comparison', {}).values())
    if incomparable or any(item['prefix']['changed_dates'] or item['future']['future_bars_changed_dates']
           or item['future']['later_drawing_changed_dates'] or item['future']['combined_changed_dates']
           or any(a['counts']['failed'] for a in item.get('ohlc', {}).values())
           or any(v for s in item['groups'].values() for k,v in s['checks'].items() if k != 'missing_price')
           for item in results.values()):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
