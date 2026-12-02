"""재생 도구의 도형 자료 분류·사본 보호 및 입력/출력 충돌을 임시 파일로 확인한다."""
from argparse import ArgumentParser, Namespace
from pathlib import Path

import pytest

from research.mvp_stabilization import replay


def test_only_recorded_and_applicable_dates_are_a():
    case = replay.Case('고정', None, None)
    days = [f'2022-01-0{i}' for i in range(1, 6)]
    rows = [{'date': d} for d in days]
    groups, coverage = replay.partitions(case, rows, days[1], [{'known_from': days[2], 'through': days[3]}], 'readable')
    assert groups == {'A': set(days[2:4]), 'B': {days[0], days[1], days[4]}}
    assert coverage == {'recorded_with_applicable_geometry': 2, 'recorded_without_applicable_geometry': 2,
                        'unrecorded': 1, 'unreadable': 0}
    groups, coverage = replay.partitions(case, rows, days[1], [], 'readable')
    assert not groups['A'] and coverage['recorded_without_applicable_geometry'] == 4


def test_a_changed_history_blocks_only_the_fixed_case_diff():
    saved = {'inputs': 'original', 'counts': {}, 'hashes': {'2022-01-01': {'decision': 'hash'}}}
    before = {'fixed': saved, 'synthetic': saved}
    after = {'fixed': dict(saved, inputs='unreadable'), 'synthetic': saved}
    diff = replay.change_report(before, after)
    assert diff['fixed']['status'] == 'input_mismatch'
    assert diff['synthetic']['changed_dates'] == {'decision': []}


@pytest.mark.parametrize('issue', ['locked', 'broken', 'inaccessible'])
def test_unreadable_history_uses_an_empty_private_copy_and_preserves_input(tmp_path, monkeypatch, issue):
    monkeypatch.syspath_prepend(str(replay.ROOT/'backend'))
    original = tmp_path/'original.jsonl'
    original.write_bytes(b'broken\n')
    lock = tmp_path/'original.jsonl.lock'
    if issue == 'locked':
        lock.touch()
    if issue == 'inaccessible':
        def denied(path):
            raise PermissionError
        monkeypatch.setattr(Path, 'read_bytes', denied)
    fallback, status, reason = replay.history_state(original, tmp_path/'copy.jsonl')
    assert status == 'unreadable' and reason and not fallback.exists()
    with original.open('rb') as f:
        assert f.read() == b'broken\n'
    assert lock.exists() == (issue == 'locked')


@pytest.mark.parametrize('conflict', ['history', 'baseline', 'second_output', 'hard_link'])
def test_output_cannot_overwrite_a_source_baseline_or_another_output(tmp_path, conflict):
    private = tmp_path/'private.json'
    private.write_bytes(b'private')
    reference = tmp_path/'before.json'
    reference.write_bytes(b'baseline')
    output = tmp_path/'after.json'
    if conflict == 'history':
        output = private
    elif conflict == 'baseline':
        output = reference
    elif conflict == 'hard_link':
        output.hardlink_to(private)
    args = Namespace(output=output, report=output if conflict == 'second_output' else None,
                     capture_base=None, compare=reference)
    with pytest.raises(SystemExit) as exc:
        replay.check_paths(ArgumentParser(), args, private)
    assert exc.value.code == 2 and private.read_bytes() == b'private' and reference.read_bytes() == b'baseline'
