"""정지한 앱의 개인 파일을 새 폴더에 백업하거나, 검증한 백업을 새 복원 폴더로 복사한다."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.services import rapid_drop_support_history as journal
from app.services.personal_data_paths import personal_directory

DRAWINGS = 'merged/manual_lines.db'
TRADES = 'trades.db'
HISTORY = 'rapid_drop_support_versions.jsonl'
MANIFEST = 'snapshot.json'


def digest(path):
    with path.open('rb') as stream:
        result = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
        return result.hexdigest()


def fingerprints(paths):
    for key, path in paths.items():
        suffixes = ['.lock'] if key == HISTORY else ['-wal', '-shm', '-journal']
        if any(Path(str(path) + suffix).exists() for suffix in suffixes):
            raise ValueError('사용 중인 DB 또는 이력 잠금이 있습니다. 앱을 정상 종료하고 다시 실행하세요.')
    return {key: digest(path) if path.exists() else None for key, path in paths.items()}


def transfer(source, destination, *, restore=False, history=None):
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError('이미 존재하는 대상입니다. 새 폴더 이름을 사용하세요.')
    parent = destination.parent.resolve(strict=True)
    destination = parent / destination.name
    if destination.is_relative_to(ROOT) or destination.is_relative_to(source):
        raise ValueError('저장소와 원본 폴더 밖의 개인 경로를 선택하세요.')
    paths = {key: source / key for key in (DRAWINGS, TRADES, HISTORY)}
    if history is not None:
        paths[HISTORY] = history.resolve()
    before = fingerprints(paths)
    if not any(before.values()):
        raise ValueError('백업할 도형 DB, 매매 DB 또는 도형 이력을 찾을 수 없습니다.')
    manifest = {'version': 1, 'sha256': before}
    if restore and json.loads((source / MANIFEST).read_text('utf8')) != manifest:
        raise ValueError('백업 목록과 파일 해시가 다릅니다.')

    with TemporaryDirectory(dir=parent, prefix='.ccx-transfer-') as temp:
        staged = Path(temp) / 'data'
        staged.mkdir(mode=0o700)
        for key, fingerprint in before.items():
            if fingerprint is None:
                continue
            target = staged / key
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(paths[key], target)
            if digest(target) != fingerprint:
                raise ValueError('복사 도중 데이터가 변경됐습니다.')
            if key == HISTORY:
                journal.load_drawing_versions(path=target)
            else:
                with closing(sqlite3.connect(target.as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
                    if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                        raise ValueError('사본의 SQLite 무결성 검사에 실패했습니다.')
        if fingerprints(paths) != before:
            raise ValueError('작업 중 원본이 변경됐습니다. 모든 쓰기 작업을 종료하고 다시 실행하세요.')
        if not restore:
            (staged / MANIFEST).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf8')
        if destination.exists() or destination.is_symlink():
            raise ValueError('대상 폴더가 이미 생성됐습니다.')
        staged.rename(destination)
    return sum(value is not None for value in before.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    backup = sub.add_parser('backup', help='현재 실행 설정의 개인 데이터를 백업')
    backup.add_argument('destination', type=Path)
    restore = sub.add_parser('restore', help='백업을 검증하고 새 데이터 폴더에 복원')
    restore.add_argument('source', type=Path)
    restore.add_argument('destination', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'restore':
            count = transfer(args.source, args.destination, restore=True)
        else:
            history = os.environ.get(journal.ENV_PATH)
            count = transfer(personal_directory(), args.destination, history=Path(history) if history else None)
        print(f'개인 파일 {count}개 검증 완료 · {args.destination.resolve()}')
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f'개인 데이터 복사 중단 · {error}\n')


if __name__ == '__main__':
    main()
