"""Windows에서 CoinCloudX 일봉 관찰 화면을 열고 두 로컬 서버를 함께 관리한다."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
HOST = '127.0.0.1'
CHART = f'http://{HOST}:5173/?view=observation'
LOCAL_HTTP = build_opener(ProxyHandler({}))
PYTHON_SETUP = (r'py -3.13 -m venv backend\.venv' + '\n' +
                r'.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt')
NODE_SETUP = r'npm.cmd --prefix frontend ci'


class StartupError(Exception):
    pass


def runtimes(root, node):
    python = root / 'backend/.venv/Scripts/python.exe'
    if not python.is_file():
        raise StartupError(f'백엔드 Python 환경이 없습니다. 저장소 루트에서 실행하세요.\n{PYTHON_SETUP}')
    executable = shutil.which(node)
    if not executable:
        raise StartupError('Node.js를 찾을 수 없습니다. Node.js 24.15 이상을 설치하거나 --node에 node.exe 경로를 지정하세요.')
    vite = root / 'frontend/node_modules/vite/bin/vite.js'
    if not vite.is_file():
        raise StartupError(f'프런트 의존성이 없습니다. 저장소 루트에서 실행하세요.\n{NODE_SETUP}')
    version = subprocess.run([executable, '--version'], capture_output=True, text=True, timeout=10)
    try:
        major, minor = map(int, version.stdout.strip().lstrip('v').split('.')[:2])
    except ValueError:
        raise StartupError(f'Node.js 버전을 확인할 수 없습니다. --node에 node.exe 경로를 지정하세요.\n{executable}') from None
    if version.returncode or not (major == 20 and minor >= 19 or (major, minor) >= (22, 12)):
        raise StartupError(f'Vite 8을 실행할 수 없는 Node.js {version.stdout.strip()}입니다. Node.js 24.15 이상을 사용하세요.')
    return python, executable, vite


def available(port):
    with socket.socket() as sock:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
        except OSError as exc:
            raise StartupError(f'{HOST}:{port}를 열 수 없습니다. 포트를 사용하는 터미널을 확인하세요. ({exc})') from exc


def stop(process):
    if process.poll() is not None:
        return
    try:
        process.send_signal(signal.CTRL_BREAK_EVENT)
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        # 콘솔 신호를 받지 못할 때도 이번에 시작한 자식과 그 하위 프로세스만 정리한다.
        if process.poll() is None:
            subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
        process.wait(timeout=5)


def check_servers(servers):
    for name, process, setup in servers:
        status = process.poll()
        if status is not None:
            raise StartupError(f'{name} 서버가 종료됐습니다(코드 {status}). 위 오류와 의존성을 확인하세요.\n{setup}')


def wait_ready(servers):
    pending = {f'http://{HOST}:8000/health', CHART}
    deadline = time.monotonic() + 45
    while pending:
        check_servers(servers)
        for url in tuple(pending):
            try:
                with LOCAL_HTTP.open(url, timeout=.5) as response:
                    if response.status == 200:
                        pending.remove(url)
            except (OSError, URLError):
                pass
        if pending and time.monotonic() >= deadline:
            raise StartupError('45초 동안 응답이 없습니다. 서버 로그를 확인하세요.\n' + '\n'.join(sorted(pending)))
        if pending:
            time.sleep(.2)
    check_servers(servers)


def run(root, node='node', open_browser=True):
    python, node, vite = runtimes(root, node)
    for port in (8000, 5173):
        available(port)
    env = dict(os.environ, CCX_ENABLE_UNIFIED_SIGNALS='1', CCX_ENABLE_BREAKOUT_RETEST='1',
               CCX_ENABLE_ROUNDED_STRUCTURE='1', CCX_ENABLE_SIGNAL_CONTEXT_EXPLANATIONS='1',
               CCX_ENABLE_DECISION_GUIDANCE='1', CCX_ENABLE_DAILY_BULLISH_ENGULFING='1',
               CCX_ENABLE_STRUCTURE_OVERLAYS='1')
    commands = [
        ('백엔드', [python, '-B', '-m', 'uvicorn', 'app.main:app', '--host', HOST, '--port', '8000'],
         root / 'backend', env, PYTHON_SETUP),
        ('프런트', [node, '--dns-result-order=ipv4first', vite, '--host', HOST, '--port', '5173', '--strictPort'],
         root / 'frontend', os.environ, NODE_SETUP),
    ]
    servers = []
    with ExitStack() as stack:
        for name, args, cwd, child_env, setup in commands:
            process = subprocess.Popen(args, cwd=cwd, env=child_env, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            stack.callback(stop, process)
            servers.append((name, process, setup))
        wait_ready(servers)
        print(f'관찰 화면 준비 완료 · {CHART}\n종료하려면 이 터미널에서 Ctrl+C를 누르세요.', flush=True)
        if open_browser:
            webbrowser.open(CHART)
        while True:
            check_servers(servers)
            time.sleep(.4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node', default='node', help='휴대용 node.exe 경로 (기본값은 PATH의 node)')
    parser.add_argument('--no-browser', action='store_true', help='브라우저 자동 열기 생략')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.exit(1, '이 실행기는 Windows용입니다.\n')
    # Windows 콘솔에서 Ctrl+Break로도 같은 종료 절차를 거친다.
    signal.signal(signal.SIGBREAK, signal.default_int_handler)
    try:
        run(ROOT, args.node, not args.no_browser)
    except KeyboardInterrupt:
        print('관찰 서버를 종료했습니다.')
    except (StartupError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'관찰 실행 오류 · {exc}\n')


if __name__ == '__main__':
    main()
