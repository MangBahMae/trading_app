"""PR #5와 현재 코드에서 선택일 12건의 기존 일봉 API 응답을 임시 데이터로 비교한다."""
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

BASE = '2eac631bc66e76fc6f547be2eb698d881c30d01e'
ROUTES = ('chart-structure', 'double-top', 'rise-response', 'rapid-drop', 'breakout-retest')


def snapshot():
    # 자식 프로세스는 해당 버전의 작업 디렉터리에 있는 모듈만 로드한다.
    sys.path.insert(0, str(Path.cwd()))
    import pandas as pd
    from fastapi.testclient import TestClient
    from research.rise_response.validation import dashboard, example, isolated
    from app.main import app
    from test_chart_structure import bars, SETUP, BREAK, RETEST, LOSS
    from test_double_top import LIFECYCLE

    def fixture(prices):
        frame = bars(prices)
        frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
        return frame, []

    samples = [('W', fixture(SETUP + [BREAK, RETEST, LOSS]), [7, 8, 9, 10]),
               ('M', fixture(LIFECYCLE), [7, 8, 9, 12, 14]), ('support', example('support_fail'), [1, 2, 4])]
    result = {}
    for case, sample, positions in samples:
        with isolated(case, fixture=sample), ExitStack() as stack, TestClient(app) as client:
            for flag in ('ENABLE_BREAKOUT_RETEST', 'ENABLE_CHART_STRUCTURE_SIGNALS', 'ENABLE_DOUBLE_TOP_SIGNALS',
                         'ENABLE_TRIPLE_STRUCTURE_SIGNALS'):
                if hasattr(dashboard.feature_flags, flag):
                    stack.enter_context(patch.object(dashboard.feature_flags, flag, True))
            for index in positions:
                day = sample[0].open_time.iloc[index].date().isoformat()
                for route in ROUTES:
                    response = client.get('/api/' + route, params={'date': day})
                    response.raise_for_status()
                    data = response.json()
                    payload = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
                    result[f'{case}/{day}/{route}'] = [sha256(payload.encode()).hexdigest(),
                                                      len(data.get('events', data.get('signals', [])))]
    print(json.dumps(result))


def run(root, script=Path(__file__).resolve(), options=()):
    raw = subprocess.check_output([sys.executable, '-B', str(script), '--snapshot', *options], cwd=root)
    return json.loads(raw)


def compare(*, base=BASE, routes=ROUTES, script=Path(__file__).resolve(), after_options=()):
    root = Path(__file__).resolve().parents[2]
    paths = ['backend/app', 'backend/tests', 'research/rise_response/validation.py',
             'research/ccx_rapid_drop/rapid_drop.py', 'research/ccx_rapid_drop/example_config.json']
    archive = subprocess.check_output(['git', 'archive', base, *paths], cwd=root)
    with TemporaryDirectory(prefix='ccx-regression-baseline-') as checkout:
        with tarfile.open(fileobj=BytesIO(archive)) as files:
            files.extractall(checkout, filter='data')
        before = run(checkout, script)
    after = run(root, script, after_options)
    assert set(before) == set(after)
    changed = [key for key in before if before[key] != after[key]]
    counts = defaultdict(lambda: [0, 0])
    for key, (_, count) in before.items():
        total = counts[key.split('/', 2)[-1]]
        total[0] += count
        total[1] += after[key][1]
    print(f'기존 API 응답 {len(after)}건, 변경 {len(changed)}건')
    for route in routes:
        print(f'{route}  {counts[route][0]} → {counts[route][1]}')
    if changed:
        raise SystemExit('\n'.join(changed))


if __name__ == '__main__':
    if sys.argv[1:] == ['--snapshot']:
        snapshot()
    else:
        compare()
