"""서로 다른 앱 프로세스와 안전 사본에서 도형 버전·과거 판단을 대조한다."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TRANSFER = ROOT / 'tools/personal_backup.py'


def run_app(data, action):
    env = {**os.environ, 'CCX_PERSONAL_DATA_DIR': str(data), 'CCX_ENABLE_UNIFIED_SIGNALS': '1',
           'CCX_ENABLE_BREAKOUT_RETEST': '1', 'PYTHONIOENCODING': 'utf-8'}
    env.pop('CCX_RAPID_DROP_SUPPORT_HISTORY', None)
    result = subprocess.run([sys.executable, '-B', __file__, action], cwd=ROOT, env=env,
                            check=True, capture_output=True, encoding='utf8')
    return json.loads(result.stdout)


def transfer(*args, data=None, success=True):
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    env.pop('CCX_RAPID_DROP_SUPPORT_HISTORY', None)
    if data is not None:
        env['CCX_PERSONAL_DATA_DIR'] = str(data)
    proc = subprocess.run([sys.executable, '-B', str(TRANSFER), *map(str, args)], env=env,
                          capture_output=True, encoding='utf8')
    assert (proc.returncode == 0) == success, proc.stderr


def test_restart_backup_restore_preserve_drawings_and_prior_decisions(tmp_path):
    source, backup, recovered = (tmp_path / p for p in ('source', 'backup', 'restored'))
    first = run_app(source, 'write')
    assert first == run_app(source, 'read')
    assert first['prices'] == [95.] and len(first['versions']) == 3
    assert [row['context']['levels'] for row in first['days']][0] == ['당시 수동 도형 이력 미확인']
    transfer('backup', backup, data=source)
    transfer('restore', backup, recovered)
    assert run_app(recovered, 'read') == first
    transfer('restore', backup, recovered, success=False)
    (backup / 'rapid_drop_support_versions.jsonl').unlink()
    transfer('restore', backup, tmp_path / 'incomplete', success=False)
    assert not (tmp_path / 'incomplete').exists()


@pytest.mark.parametrize('issue', ['journal', 'sidecar', 'corrupt'])
def test_backup_rejects_incomplete_sources(tmp_path, issue):
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'trades.db').write_bytes(b'invalid database bytes')
    if issue == 'journal':
        (data / 'rapid_drop_support_versions.jsonl.lock').touch()
    if issue == 'sidecar':
        (data / 'trades.db-wal').touch()
    transfer('backup', tmp_path / 'out', data=data, success=False)
    assert not (tmp_path / 'out').exists()


def test_empty_history_setting_uses_the_selected_data_folder(tmp_path, monkeypatch):
    from app.services import rapid_drop_support_history as journal
    target = tmp_path / 'rapid_drop_support_versions.jsonl'
    monkeypatch.setenv(journal.ENV_PATH, '')
    monkeypatch.setattr(journal, 'DEFAULT_PATH', target)
    journal.record_snapshot([])
    assert journal.load_drawing_versions()['status'] != 'unconfirmed' and target.is_file()


def probe(action):
    from unittest.mock import patch
    sys.path.insert(0, str(ROOT / 'backend'))
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services import dashboard, rapid_drop_support_history as journal, trades
    from golden_support import load_daily_df

    frame = load_daily_df().iloc[:16].copy()
    days = ['2022-01-08', '2022-01-09', '2022-01-10', '2022-01-11', '2022-01-12']
    with TestClient(app) as client, patch.object(dashboard, '_get_base_data', return_value=(frame, [], [])):
        if action == 'write':
            original = journal.record_snapshot
            clock = iter(day + 'T10:00:00Z' for day in days[1:])
            with patch.object(journal, 'record_snapshot', side_effect=lambda rows: original(rows, next(clock))):
                line = client.post('/api/lines/horizontal', json={'price': 95.})
                zone = {'time1': '2022-01-01', 'time2': '2022-01-20', 'price1': 110, 'price2': 100}
                added = client.post('/api/lines/zone', json=zone)
                path = '/api/lines/zone/' + str(added.json()['id'])
                edited = client.put(path, json={**zone, 'price1': 120})
                removed = client.delete('/api/lines/' + str(added.json()['id']))
                assert all(r.status_code == 200 for r in (line, added, edited, removed))
            trades.list_trades()
        rows = [client.get('/api/unified-signals', params={'date': d}).json() for d in days]
        assert all(r['enabled'] and r['date'] == d and r['market'] for r, d in zip(rows, days))
        prices = [r['price1'] for r in dashboard.lines_store.list_lines('BTCUSDT', '1d', read_only=True)]
        print(json.dumps({'days': rows, 'prices': prices, 'versions': journal.load_drawing_versions(days[-1])['versions']}))


if __name__ == '__main__':
    probe(sys.argv[1])
