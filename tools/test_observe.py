"""Windows 로컬 실행기를 실제 Uvicorn/Vite, 격리된 시세와 개인 데이터로 확인한다."""
import json
import os
from pathlib import Path
from shutil import copy2, copytree, ignore_patterns
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.request import Request

from tools import observe


@unittest.skipUnless(sys.platform == 'win32', 'Windows 실행기')
class ObservationLauncherTest(unittest.TestCase):
    def test_missing_dependencies(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            with self.assertRaisesRegex(observe.StartupError, 'Python 환경'):
                observe.runtimes(root, 'node')
            binary = root / 'backend/.venv/Scripts/python.exe'
            binary.parent.mkdir(parents=True)
            binary.touch()
            with self.assertRaisesRegex(observe.StartupError, 'Node.js를 찾을'):
                observe.runtimes(root, str(root / 'missing-node.exe'))
            with self.assertRaisesRegex(observe.StartupError, '프런트 의존성'):
                observe.runtimes(root, 'node')

    def test_port_check_leaves_owner_running(self):
        with socket.socket() as owner:
            owner.bind((observe.HOST, 0))
            owner.listen()
            port = owner.getsockname()[1]
            with self.assertRaisesRegex(observe.StartupError, str(port)):
                observe.available(port)
            with socket.create_connection((observe.HOST, port), timeout=1):
                pass

    def test_real_servers_stop_and_restart_in_isolated_copy(self):
        source = observe.ROOT
        interpreter = source / 'backend/.venv/Scripts/python.exe'
        for port in (8000, 5173):
            observe.available(port)
        with TemporaryDirectory(prefix='ccx-observation-run-') as folder:
            root = Path(folder)
            (root / 'tools').mkdir()
            copy2(source / 'tools/observe.py', root / 'tools/observe.py')
            copytree(source / 'backend/app', root / 'backend/app', ignore=ignore_patterns('__pycache__'))
            scripts = root / 'backend/.venv/Scripts'
            scripts.mkdir(parents=True)
            copy2(interpreter, scripts / 'python.exe')
            copy2(interpreter.parents[1] / 'pyvenv.cfg', scripts.parent / 'pyvenv.cfg')
            research = root / 'research/ccx_rapid_drop'
            research.mkdir(parents=True)
            for name in ('rapid_drop.py', 'example_config.json'):
                copy2(source / 'research/ccx_rapid_drop' / name, research / name)
            # Vite가 만드는 .vite, .vite-temp까지 원본 node_modules와 분리한다.
            frontend = source / 'frontend'
            def ignore_frontend(directory, names):
                ignored = ignore_patterns('.vite', '.vite-temp', '__pycache__')(directory, names)
                if Path(directory) == frontend:
                    ignored.add('dist')
                return ignored
            copytree(frontend, root / 'frontend', ignore=ignore_frontend)
            fixtures = source / 'backend/tests/fixtures'
            csv = root / 'daily.csv'
            copy2(next(fixtures.glob('BTCUSDT_1d_*.csv')), csv)
            # 실제 앱에 고정 시세만 주입한다. 테스트에서 네트워크 시세 요청을 허용하지 않는다.
            with (root / 'backend/app/main.py').open('a', encoding='utf-8') as temp_app:
                temp_app.write('''
import os
import pandas as pd
from app.services import dashboard as test_dashboard
from unittest.mock import Mock
import requests
requests.sessions.Session.send = Mock(side_effect=AssertionError('external network'))
_fixture = pd.read_csv(os.environ['CCX_TEST_DAILY'], parse_dates=['open_time','close_time']).iloc[:16]
test_dashboard._get_base_data = lambda _: (_fixture, {}, [])
''')
            env = dict(os.environ, PYTHONPATH=str(interpreter.parents[1] / 'Lib/site-packages'),
                       PYTHONIOENCODING='utf-8', CCX_TEST_DAILY=str(csv), CCX_PERSONAL_DATA_DIR=str(root / 'personal'),
                       CCX_RAPID_DROP_SUPPORT_HISTORY=str(root / 'personal/history.jsonl'))
            args = [str(interpreter), '-B', str(root / 'tools/observe.py'), '--no-browser']
            for attempt in range(2):
                command = args
                if attempt and os.environ.get('CCX_TEST_NODE'):
                    command = [*args, '--node', os.environ['CCX_TEST_NODE']]
                log = root / f'{attempt}.log'
                with log.open('wb') as sink:
                    process = subprocess.Popen(command, env=env, cwd=root, stdout=sink, stderr=sink,
                                               creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
                    try:
                        limit = time.monotonic() + 55
                        while '관찰 화면 준비 완료' not in log.read_text(encoding='utf-8', errors='replace'):
                            if time.monotonic() >= limit or process.poll() is not None:
                                self.fail(log.read_text(encoding='utf-8', errors='replace'))
                            time.sleep(.2)
                        with observe.LOCAL_HTTP.open(observe.CHART, timeout=5) as page:
                            self.assertIn(b'/src/main', page.read())
                        base = f'http://{observe.HOST}:5173/api/'
                        with observe.LOCAL_HTTP.open(base + 'unified-signals?date=2022-01-08', timeout=8) as api:
                            data = json.load(api)
                            self.assertTrue(data['enabled'])
                            self.assertEqual(data['guidance']['date'], data['date'])
                            self.assertIsInstance(data['structure_overlays'], list)
                            self.assertIn(data['daily_bullish_engulfing']['shape']['status'],
                                          ('detected', 'not_detected'))
                        # 브라우저 토글과 별개로 실제 저장 요청에서만 설정한 임시 이력이 만들어진다.
                        edit = Request(base + 'lines/horizontal', b'{"price":100}', {'Content-Type': 'application/json'})
                        with observe.LOCAL_HTTP.open(edit, timeout=5) as api:
                            self.assertEqual(json.load(api)['id'], attempt + 1)
                        self.assertTrue(Path(env['CCX_RAPID_DROP_SUPPORT_HISTORY']).is_file())
                        if attempt == 0:
                            second = subprocess.run(args, env=env, cwd=root, capture_output=True, timeout=10)
                            self.assertNotEqual(second.returncode, 0)
                            self.assertIn(b'8000', second.stderr)
                            self.assertIsNone(process.poll())
                    finally:
                        if process.poll() is None:
                            process.send_signal(signal.CTRL_BREAK_EVENT)
                        process.wait(timeout=20)
                self.assertEqual(process.returncode, 0, log.read_text(encoding='utf-8', errors='replace'))
                for port in (8000, 5173):
                    with self.assertRaises(OSError):
                        socket.create_connection((observe.HOST, port), timeout=.5)
            # 한 서버의 import 실패도 사용자에게 알리고 먼저 시작한 다른 서버를 회수한다.
            (root / 'backend/app/main.py').write_text('raise ImportError("fixture missing dependency")', encoding='utf-8')
            failed = subprocess.run(args, cwd=root, env=env, capture_output=True, timeout=30)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(b'fixture missing dependency', failed.stderr)
            self.assertIn(b'backend\\requirements.txt', failed.stderr)
            for port in (8000, 5173):
                with self.assertRaises(OSError):
                    socket.create_connection((observe.HOST, port), timeout=.5)


if __name__ == '__main__':
    unittest.main()
