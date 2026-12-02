"""PR #6과 통합 요약 조회 직후의 기존 실험 API·시장 상태·일봉/주봉 대시보드를 대조한다."""
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

BASE = '98f72436549c9ecaeb85399392319f373392ae83'
DAILY = ('rapid-drop', 'rise-response', 'breakout-retest', 'chart-structure', 'double-top', 'triple-structure')
DASHBOARDS = ('dashboard', 'dashboard/weekly', 'market-state')


def snapshot(unified_on):
    # 각 버전에서 동일한 고정·합성 입력과 임시 DB를 사용한다.
    sys.path.insert(0, str(Path.cwd()))
    import pandas as pd
    from fastapi.testclient import TestClient
    from research.rise_response.validation import dashboard, example, isolated
    from app.main import app
    from test_rapid_drop_signals import BOUNCE, DOJI, HAMMER, synthetic_frame
    from triple_examples import frame_for

    def drawing(kind, price, top=None):
        zone = kind == 'zone'
        return dict(id=7, symbol='BTCUSDT', interval='1d', line_type=kind,
                    time1='2022-01-01' if zone else None, time2='2022-06-01' if zone else None,
                    price1=top if zone else price, price2=price if zone else None, created_at='2022-01-01T00:00:00Z')

    fixed = example('fixed')[0].iloc[:240].copy()
    samples = [
        ('triple_bottom', frame_for('triple_bottom'), [drawing('horizontal', 113)], [7, 12, 14, 16, 19]),
        ('triple_top', frame_for('triple_top'), [drawing('horizontal', 97)], [7, 12, 14, 17, 19]),
        ('rapid_drop', synthetic_frame(DOJI, BOUNCE, HAMMER), [drawing('zone', 96, 98)], [4, 5, 7]),
        ('high_retry', *example('high_retry'), [6, 8]),
        ('fixed', fixed, [], [-1]),
    ]
    result = {}
    for case, frame, lines, positions in samples:
        if 'close_time' not in frame:
            frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
        with isolated(case, fixture=(frame, lines)), ExitStack() as stack, TestClient(app) as client:
            for flag in ('ENABLE_BREAKOUT_RETEST', 'ENABLE_CHART_STRUCTURE_SIGNALS', 'ENABLE_DOUBLE_TOP_SIGNALS',
                         'ENABLE_TRIPLE_STRUCTURE_SIGNALS'):
                stack.enter_context(patch.object(dashboard.feature_flags, flag, True))
            if unified_on:
                stack.enter_context(patch.object(dashboard.feature_flags, 'ENABLE_UNIFIED_SIGNALS', True))
            for position in positions:
                day = frame.open_time.iloc[position].date().isoformat()
                if unified_on:
                    response = client.get('/api/unified-signals', params={'date': day})
                    response.raise_for_status()
                    summary = response.json()
                    assert summary['enabled'] and summary['date'] == day
                    assert summary['context'] and summary['market'], (case, day, summary['warnings'])
                routes = (*DAILY, *DASHBOARDS) if case == 'fixed' else DAILY
                for route in routes:
                    response = client.get('/api/' + route, params={'date': day} if route in DAILY else {})
                    response.raise_for_status()
                    data = response.json()
                    payload = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
                    if route == 'market-state':
                        count = len(data['candles'])
                    elif route in DASHBOARDS:
                        count = sum(len(items) for items in data['signals'].values())
                    else:
                        assert data['enabled'] and data['date'] == day
                        count = len(data.get('events', data.get('signals', [])))
                    result[f'{case}/{day}/{route}'] = [sha256(payload.encode()).hexdigest(), count]
    print(json.dumps(result))


if __name__ == '__main__':
    if '--snapshot' in sys.argv:
        snapshot(unified_on='--unified-on' in sys.argv)
    else:
        from argparse import ArgumentParser
        from research.triple_structure.check_regression import compare

        parser = ArgumentParser(description=__doc__)
        parser.add_argument('--base', default=BASE, help='기존 API 전체 응답을 대조할 기준 Git 커밋')
        compare(base=parser.parse_args().base, routes=(*DAILY, *DASHBOARDS),
                script=Path(__file__).resolve(), after_options=('--unified-on',))
