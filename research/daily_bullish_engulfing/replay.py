"""고정 BTCUSDT를 한 번 재생하며 상승 장악형 연결 전후의 같은 날 판단을 대조한다."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from decimal import Decimal
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.plan_completion.validate import ROOT, paths


REACTION_NAMES = {'auto_band': '자동 기준대', 'double_bottom': '더블바텀',
                  'triple_bottom': '트리플바텀', 'rounded_bottom': '둥근 바닥'}


def expected_dates(fixture):
    with fixture.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    dates = set()
    for prev, today in zip(rows, rows[1:]):
        po, pc, o, c = map(Decimal, (prev['open'], prev['close'], today['open'], today['close']))
        if pc < po and c > o and o <= pc and c >= po and (o < pc or c > po):
            dates.add(today['open_time'][:10])
    return dates


def audit(frame, *, last_only=False):
    from app.services import dashboard, engulfing_evidence, unified_context, unified_signals

    attach = engulfing_evidence.attach
    describe = unified_context.describe
    explain = unified_context.explain
    last = frame.open_time.iloc[-1].date().isoformat()
    before = {}
    original_cautions = {}
    detail_cautions = {}
    changes = {}
    contracts = Counter()

    def compare_attachment(result, shape, reactions, manual_history, candidate_evidence):
        day = shape['current']['date']
        if last_only and day != last:
            return attach(result, shape, reactions, manual_history, candidate_evidence)
        prior = deepcopy(result['signals'])
        decision = deepcopy(result['decision'])
        before[day] = (decision, prior)
        evidence = attach(result, shape, reactions, manual_history, candidate_evidence)
        actual = {s['id']: s for s in result['signals']}
        originals = {s['id'] for s in prior}
        assert len(actual) == len(result['signals'])
        for s in prior:
            new = actual[s['id']]
            protected = set(s) - {'evidence'}
            if s['direction'] == 'neutral' and new['direction'] == 'long':
                assert s['stage'] == 'watch' and new['bullish_engulfing'][-1]['shape']['occurred_on'] == day
                protected -= {'direction', 'label'}
            assert all(new[key] == s[key] for key in protected), (day, s['id'])
            assert all(line in new['evidence'] for line in s['evidence'])
            if s['stage'] in ('long_candidate', 'short_candidate'):
                contracts['candidate_rows'] += 1
        for key in actual.keys() - originals:
            s = actual[key]
            assert (s['stage'], s['direction'], s['status'], s['occurred_on']) == ('watch', 'long', 'new', day)
            contracts['new_observation_rows'] += 1
        if result['decision'] != decision:
            assert reactions and shape['status'] == 'detected'
            changes[day] = (decision, result['decision'])
        return evidence

    def compare_context(index, averages, bar, rise, facts, versions, decision, signals, **kwargs):
        day = rise['date']
        answer = describe(index, averages, bar, rise, facts, versions, decision, signals, **kwargs)
        old_decision, old_signals = before[day]
        if decision == old_decision:
            # 대표 판단이 달라진 날은 통합 서비스가 원래 판단의 주의를 따로 계산한다.
            # 판단은 같고 사건의 추가 근거만 달라진 날에도 같은 입력으로 옛 주의를 확인한다.
            old = answer if signals == old_signals else describe(index, averages, bar, rise, facts, versions,
                old_decision, old_signals, **kwargs)
            original_cautions[day] = list(old[2])
        return answer

    def compare_details(**kwargs):
        answer = explain(**kwargs)
        day = kwargs['rise']['date']
        decision, signals = before[day]
        old = answer if signals == kwargs['signals'] and decision == kwargs['decision'] else explain(
            **{**kwargs, 'decision': decision, 'signals': signals})
        detail_cautions[day] = (old['cautions'], old['evidence'])
        return answer

    with patch.multiple(dashboard.feature_flags, ENABLE_UNIFIED_SIGNALS=True, ENABLE_ROUNDED_STRUCTURE=True,
                        ENABLE_BREAKOUT_RETEST=True, ENABLE_SIGNAL_CONTEXT_EXPLANATIONS=True,
                        ENABLE_DECISION_GUIDANCE=True, ENABLE_DAILY_BULLISH_ENGULFING=True), \
            patch.object(engulfing_evidence, 'attach', compare_attachment), \
            patch.object(unified_context, 'describe', compare_context), \
            patch.object(unified_context, 'explain', compare_details):
        as_of = frame.close_time.iloc[-1].ceil('D')
        if last_only:
            with patch.object(unified_signals.drop, 'closed_daily_through', return_value=frame), \
                    patch.object(unified_signals.journal, 'load_drawing_versions',
                                 return_value=dict(versions=[], status='unrecorded')):
                rows = [unified_signals.response_for_date(frame.open_time.iloc[-1].date(), now=as_of)]
        else:
            rows = unified_signals._rows(frame, (), True, drawings_recorded=False, now=as_of)
    assert len(rows) == len(before) == len(original_cautions) == len(detail_cautions) == (1 if last_only else len(frame))
    return rows, changes, original_cautions, detail_cautions, contracts


def summarize(rows, changes, original_cautions, detail_cautions, expected):
    categories = defaultdict(list)
    sources = Counter()
    journal = []
    detail_changes, support_days = [], []
    changed_ids_only = 0
    for row in rows:
        day = row['date']
        event = row['daily_bullish_engulfing']
        shape = event['shape']
        matches = day in expected
        assert (shape['status'] == 'detected') == matches, (day, shape['status'])
        assert event['manual_history'] == 'unknown'
        reactions = event['reactions']
        signals = {s['id']: s for s in row['signals']}
        targets = [signals[k] for item in reactions for k in item['linked_event_ids']]
        if matches:
            categories[event['classification']].append(day)
        assert not reactions or (matches and targets)
        has_candidate = any(s['stage'] == 'long_candidate' for s in targets)
        has_watch = any(s['stage'] in ('structure', 'watch') for s in targets)
        if reactions:
            categories['any_reaction'].append(day)
            sources.update({item['source'] for item in reactions})
        if has_watch:
            categories['watch_targets'].append(day)
        if has_watch and has_candidate:
            categories['overlap'].append(day)
        if has_candidate:
            assert event['classification'] == 'candidate_evidence'
        if matches and not reactions:
            categories['location_unknown'].append(day)
        for s in signals.values():
            for evidence in s.get('bullish_engulfing', ()):
                when = evidence['shape']['occurred_on']
                assert when <= day
                if when < day:
                    assert s['stage'] == 'long_candidate' and s['status'] == 'maintained', (day, s['id'])
                    if day not in categories['carried']:
                        categories['carried'].append(day)
        old, new = changes.get(day, (row['decision'], row['decision']))
        assert new == row['decision']
        added = [c for c in row['cautions'] if c not in original_cautions[day]]
        removed = [c for c in original_cautions[day] if c not in row['cautions']]
        assert not removed, (day, removed)
        previous_detail, previous_evidence = detail_cautions[day]
        explanation = row['context']['explanations']
        current_detail = explanation['cautions']
        if reactions:
            support_days.append((day, len(previous_detail), len(current_detail),
                                 [v for v in explanation['evidence'] if v not in previous_evidence]))
        if previous_detail != current_detail:
            assert reactions
            detail_changes.append((day, [c for c in current_detail if c not in previous_detail],
                                   [c for c in previous_detail if c not in current_detail]))
        if old != new or added or removed:
            label = f"{old['label']} → {new['label']}" if old['label'] != new['label'] else f"{old['label']} 유지"
            ids_only = old['event_ids'] != new['event_ids'] and all(old[k] == new[k] for k in ('stage', 'direction', 'label'))
            changed_ids_only += ids_only
            reason = ', '.join(dict.fromkeys(REACTION_NAMES[r['source']] for r in reactions))
            new_ids = len(set(new['event_ids']) - set(old['event_ids']))
            lost_ids = len(set(old['event_ids']) - set(new['event_ids']))
            if new_ids or lost_ids:
                label += f' · 근거 ID 추가 {new_ids} / 제외 {lost_ids}'
            journal.append((day, label, reason or '기존 후보의 과거 근거', ' / '.join(added), ' / '.join(removed)))
            if added or removed:
                categories['cautions_changed'].append(day)
    return categories, sources, journal, changed_ids_only, detail_changes, support_days


def render(frame, categories, sources, journal, changes, ids_only, contracts, detail_changes, support_days):
    first, last = (frame.open_time.iloc[i].date() for i in (0, -1))
    lines = ['# 고정 BTCUSDT 일봉의 상승 장악형 재생', '',
             f'{first}부터 {last}까지 공개 고정 일봉 {len(frame):,}개를 한 번 재생했다. 당시 개인 도형 버전은 제공되지 않았다. '
             '각 봉에서 원본 엔진의 출력과 새 근거 연결 후 출력을 비교했다. 모양은 원본 CSV의 십진 가격 부등식과 대조했다.', '',
             '| 분류 | 날짜 수 |', '|---|---:|']
    detected = sum(len(categories[key]) for key in ('shape_only', 'support_watch', 'candidate_evidence'))
    counts = [('모양 탐지', detected), ('모양 참고만 표시', len(categories['shape_only'])),
              ('지지 관찰 대표 분류', len(categories['support_watch'])), ('기존 후보 추가 근거', len(categories['candidate_evidence'])),
              ('지지 반응 전체', len(categories['any_reaction'])), ('관찰·구조에 연결된 날', len(categories['watch_targets'])),
              ('같은 날 후보와 관찰·구조 양쪽에 연결', len(categories['overlap'])),
              ('당시 수동 이력 부재로 위치 판단이 미확정인 모양', len(categories['location_unknown'])),
              ('기존 후보의 이전 장악형 근거가 유지된 날', len(categories['carried'])),
              ('대표 판단 변경', len(changes)), ('이 중 대표 문구·단계·방향이 같고 근거 ID만 변경', ids_only),
              ('기본 영역 주의사항 변경', len(categories['cautions_changed'])), ('상세 근거 주의사항 변경', len(detail_changes))]
    lines.extend(f'| {name} | {value} |' for name, value in counts)
    lines.extend(['', '모양 참고·지지 관찰·기존 후보 분류는 날짜별로 하나씩이다. 지지 반응 전체에는 후보 근거로 쓰인 날도 포함된다. '
                  '수동 이력이 없는 날에도 자동 기준대 또는 구조 반응이 확인되면 지지 근거로 집계했다.', '',
                  '지지 반응 출처별 날짜 수는 ' + (', '.join(f'{REACTION_NAMES[k]} {v}일' for k, v in sorted(sources.items())) or '0일') + '이다.',
                  f'기존 후보 사건·날짜 조합 {contracts["candidate_rows"]:,}개에서 ID, 원본, 발생일, 가격과 기한을 검사했다. '
                  f'독립된 당일 롱 관찰은 {contracts["new_observation_rows"]}개 추가됐다.', '',
                  '## 대표 판단·주의사항 변경 날짜', '',
                  '| 마감일 | 대표 판단 | 상승 장악형의 반응 출처 | 추가 주의 | 해제 주의 |', '|---|---|---|---|---|'])
    lines.extend('| ' + ' | '.join(str(value).replace('|', '·') or '—' for value in item) + ' |' for item in journal)
    if not journal:
        lines.append('| 해당 날짜 없음 | — | — | — | — |')
    lines.extend(['', '## 상세 근거의 주의사항 변경 날짜', '',
                  '롱 관찰이 대표 근거에 들어오면 기존 설명 엔진이 그 방향에서 거래량·기울기·EMA·반대 캔들을 다시 해석한다. '
                  '다음은 상세의 `context.explanations.cautions`에서 달라진 문구다.', '',
                  '| 마감일 | 추가된 상세 주의 | 해제된 상세 주의 |', '|---|---|---|'])
    for day, added, removed in detail_changes:
        lines.append('| ' + ' | '.join((day, '<br>'.join(added) or '—', '<br>'.join(removed) or '—')) + ' |')
    if not detail_changes:
        lines.append('| 해당 날짜 없음 | — | — |')
    lines.extend(['', '지지 반응이 있던 모든 날의 상세 주의 문구 수와 추가된 설명 근거는 다음과 같다.', '',
                  '| 마감일 | 기존 상세 주의 | 새 상세 주의 | 추가된 상세 근거 |', '|---|---:|---:|---|'])
    for day, old, new, added in support_days:
        lines.append(f"| {day} | {old} | {new} | " + ('<br>'.join(added) or '—') + ' |')
    lines.extend(['', '## 화면 대조용 날짜', ''])
    for key, label in [('shape_only', '모양 참고'), ('support_watch', '지지 관찰'), ('candidate_evidence', '기존 후보 연결'),
                       ('carried', '기존 후보에 이전 발생일 유지')]:
        dates = categories[key][:3] if key == 'shape_only' else categories[key]
        lines.append(f'- {label} · ' + (', '.join(dates) or '고정 자료에서 0건'))
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='같은 폴더에 공개 집계 FIXED_REPLAY.md를 기록')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='ccx-engulf-replay-') as temp, patch.dict(os.environ, {
        'CCX_PERSONAL_DATA_DIR': temp, 'CCX_RAPID_DROP_SUPPORT_HISTORY': str(Path(temp) / 'history.jsonl'),
    }):
        paths(ROOT)
        from golden_support import DAILY_FIXTURE, load_daily_df
        frame = load_daily_df()
        rows, changes, cautions, details, contracts = audit(frame)
        categories, sources, journal, ids_only, detail_changes, support_days = summarize(
            rows, changes, cautions, details, expected_dates(DAILY_FIXTURE))
        report = render(frame, categories, sources, journal, changes, ids_only, contracts, detail_changes, support_days)
        if args.write:
            Path(__file__).with_name('FIXED_REPLAY.md').write_text(report, encoding='utf-8')
        print(report)


if __name__ == '__main__':
    main()
