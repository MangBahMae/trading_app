"""격리된 로컬 FastAPI와 실제 차트에서 통합 판단, 원본 사건 ID와 기준 가격을 확인한다."""
import argparse
from contextlib import ExitStack
from unittest.mock import patch
from urllib.parse import urlsplit

import pandas as pd
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright

from research.rise_response.browser.check_chart import click_day
from research.rise_response.browser.run_checks import ROOT, app, isolated, local_server
from app.services import dashboard, unified_signals
from app.services.unified_decisions import SOURCE_NAMES
import test_chart_structure as bottom
from unified_examples import opposite_candidates

TITLE = '통합 롱·숏 요약'
SOURCE_PATHS = {'/api/rapid-drop', '/api/rise-response', '/api/breakout-retest',
                '/api/chart-structure', '/api/double-top', '/api/triple-structure'}
SOURCE_FLAGS = ('ENABLE_RAPID_DROP_SIGNALS', 'ENABLE_RISE_RESPONSE', 'ENABLE_BREAKOUT_RETEST',
                'ENABLE_CHART_STRUCTURE_SIGNALS', 'ENABLE_DOUBLE_TOP_SIGNALS', 'ENABLE_TRIPLE_STRUCTURE_SIGNALS')


def check(page, url, selections):
    paths, errors = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def local_get(route):
        request = route.request
        if request.method == 'GET' and request.url.startswith(url + '/'):
            paths.append(urlsplit(request.url).path)
            route.continue_()
        else:
            errors.append(f'검증 서버 밖 요청 또는 쓰기 요청 {request.method} {request.url}')
            route.abort()

    page.route('**/*', local_get)
    with page.expect_response(lambda r: urlsplit(r.url).path == '/api/dashboard') as first:
        page.goto(url)
    assert first.value.ok
    days = [c['date'] for c in first.value.json()['candles']]
    toggle = page.get_by_role('checkbox', name=TITLE)
    panel = page.get_by_role('region', name=TITLE)
    expect(toggle).not_to_be_checked()
    assert '/api/unified-signals' not in paths
    for index, (number, expected) in enumerate(selections):
        day = f'2022-01-{number:02d}'
        with page.expect_response(lambda r: r.url == f'{url}/api/unified-signals?date={day}') as selected:
            if index == 0:
                assert days[-1] == day
                toggle.click()
            else:
                page.locator('canvas').first.scroll_into_view_if_needed()
                click_day(page, day, days)
        assert selected.value.ok
        data = selected.value.json()
        assert data['date'] == day and data['enabled'] and data['decision']['stage'] == expected
        expect(panel).to_have_attribute('data-date', day)
        summary = panel.locator('dl')
        expect(summary.locator('dd[data-stage]')).to_have_text(data['decision']['label'])
        expect(summary.get_by_text(data['market']['label'], exact=True)).to_be_visible()
        print(f"{day}  {data['market']['label']}  {data['decision']['label']}")
        if expected not in ('long_candidate', 'conflict'):
            continue
        details = panel.locator('details')
        if details.get_attribute('open') is None:
            panel.get_by_text('판정 근거와 원본 사건', exact=True).click()
        candle_evidence = [line for line in data['market']['evidence'] if line.startswith('캔들 판정')]
        if expected == 'long_candidate':
            assert candle_evidence, '이 재시험 봉에서는 원본 역망치형 판정을 확인해야 합니다.'
        for line in candle_evidence:
            expect(details.get_by_text(line, exact=True)).to_be_visible()
        if expected == 'conflict':
            expect(details.get_by_role('list', name='롱 방향 근거')).to_be_visible()
            expect(details.get_by_role('list', name='숏 방향 근거')).to_be_visible()
        for item in data['signals']:
            if item['id'] not in data['decision']['event_ids']:
                continue
            entry = details.locator('li[data-event-id]').filter(has_text=f"대표 사건 ID · {item['id']}")
            expect(entry).to_be_visible()
            for source_id in item['source_ids']:
                expect(entry).to_contain_text(source_id)
            assert item['reference_price'] is not None
            expect(entry.get_by_text(f"기준 가격 {item['reference_price']:g}", exact=True)).to_be_visible()
            names = ' · '.join(SOURCE_NAMES[key] for key in item['sources'])
            expect(entry.get_by_text('출처 · ' + names, exact=True)).to_be_visible()
        panel.get_by_text('판정 근거와 원본 사건', exact=True).click()
    page.get_by_role('radio', name='1W').click()
    expect(panel).to_have_count(0)
    expect(toggle).to_have_count(0)
    assert not SOURCE_PATHS.intersection(paths) and paths.count('/api/unified-signals') == len(selections)
    assert not errors, errors


def line(identifier, price):
    return dict(id=identifier, line_type='horizontal', price1=price, price2=None, time1=None, time2=None,
                symbol='BTCUSDT', interval='1d', created_at='2022-01-01T00:00:00Z')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', help='브라우저 채널. 생략하면 Playwright Chromium 사용')
    args = parser.parse_args()
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    w = bottom.bars(bottom.SETUP + [bottom.WICK, bottom.BREAK, bottom.ABOVE, bottom.RETEST])
    conflict, _ = opposite_candidates()
    samples = [(w, [line(7, 60.)], [(12, 'long_candidate'), (10, 'structure'), (8, 'watch')]),
               (conflict, [line(7, 100.), line(8, 110.)], [(5, 'conflict')])]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        try:
            for frame, lines, selections in samples:
                frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
                with isolated('unified', fixture=(frame, lines)), ExitStack() as stack:
                    flags = dashboard.feature_flags
                    for flag in SOURCE_FLAGS:
                        stack.enter_context(patch.object(flags, flag, False))
                    stack.enter_context(patch.object(flags, 'ENABLE_UNIFIED_SIGNALS', True))
                    stack.enter_context(patch.object(unified_signals, 'DATA_SOURCE', 'synthetic_demo'))
                    url = stack.enter_context(local_server())
                    page = browser.new_page(viewport=dict(width=1440, height=960), service_workers='block')
                    try:
                        check(page, url, selections)
                    finally:
                        page.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
