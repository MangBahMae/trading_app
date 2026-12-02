"""합성 더블탑 한 건을 실제 일봉 차트에서 선택해 패널·API·기존 사건 연결을 대조한다."""
import argparse
from unittest.mock import patch
from urllib.parse import urlsplit

import pandas as pd
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright

from research.rise_response.browser.check_chart import click_day
from research.rise_response.browser.run_checks import ROOT, app, isolated, local_server
from app.services import dashboard
from test_double_top import LIFECYCLE, bars

TITLE = '고점 재시도·더블탑 · 실험'


def check(page, url):
    requests, errors = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def local_get(route):
        req = route.request
        if req.method == 'GET' and req.url.startswith(url + '/'):
            requests.append(req.url)
            route.continue_()
        else:
            errors.append(f'허용 범위 밖 요청 {req.method} {req.url}')
            route.abort()

    page.route('**/*', local_get)
    with page.expect_response(lambda r: urlsplit(r.url).path == '/api/dashboard') as result:
        page.goto(url)
    assert result.value.ok
    days = [c['date'] for c in result.value.json()['candles']]
    toggle = page.get_by_role('checkbox', name=TITLE)
    expect(toggle).not_to_be_checked()
    assert all('/api/double-top' not in request for request in requests)
    region = page.get_by_role('region', name=TITLE)
    cases = [(15, 'invalidated'), (8, 'high_retry'), (9, 'high_retry_failed'),
             (10, 'double_top_confirmed'), (12, 'double_top_confirmed'), (13, 'neckline_retest_short')]
    for index, (number, kind) in enumerate(cases):
        day = f'2022-01-{number:02d}'
        with page.expect_response(lambda r: r.url == f'{url}/api/double-top?date={day}') as selected:
            if index == 0:
                toggle.click()
            else:
                page.locator('canvas').first.scroll_into_view_if_needed()
                click_day(page, day, days)
        assert selected.value.ok
        data = selected.value.json()
        signal = data['signal']
        assert data['date'] == day and data['data_source'] == 'synthetic_demo' and signal['kind'] == kind
        expect(region).to_have_attribute('data-date', day)
        expect(region.get_by_text(signal['label'], exact=True)).to_be_visible()
        if kind == 'high_retry_failed':
            rise = page.get_by_role('checkbox', name='상승·급등 대응 · 실험')
            with page.expect_response(lambda r: r.url == f'{url}/api/rise-response?date={day}') as original:
                rise.click()
            assert any(e['id'] == signal['linked_event_id'] for e in original.value.json()['events'])
            expect(region.get_by_text('같은 판단은 상승 대응 패널에 표시했습니다.')).to_be_visible()
            expect(region.get_by_text(signal['label'], exact=True)).to_have_count(0)
            rise.click()
        if number == 10:
            expect(region.get_by_text(signal['long_exit']['label'], exact=True)).to_be_visible()
            expect(region.get_by_text('숏 후보 · 넥라인 재시험 저항', exact=True)).to_have_count(0)
        if number == 12:
            expect(region.get_by_text('주의 · 아래쪽 접촉 후 재하락 대기', exact=False)).to_be_visible()
            assert not data['events']
        if kind == 'neckline_retest_short':
            breakout = page.get_by_role('checkbox', name='돌파·재시험 · 실험')
            with page.expect_response(lambda r: r.url == f'{url}/api/breakout-retest?date={day}') as original:
                breakout.click()
            candidate, = [e for e in original.value.json()['events'] if e['type'] == 'short_candidate']
            assert candidate['id'] == signal['linked_event_id'] and not data['events']
            expect(region.get_by_text('같은 판단은 돌파·재시험 패널에 표시했습니다.')).to_be_visible()
            expect(region.get_by_text(signal['label'], exact=True)).to_have_count(0)
            expect(page.get_by_role('list', name='선택일 돌파·재시험').get_by_text(candidate['label'], exact=True)).to_be_visible()
        print(f"{day}  {signal['label']}  {signal['publication']}")
    page.get_by_role('radio', name='1W').click()
    expect(toggle).to_have_count(0)
    expect(region).to_have_count(0)
    assert sum('/api/double-top?' in request for request in requests) == len(cases)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', help='설치된 브라우저 채널. 생략하면 Playwright Chromium 사용')
    args = parser.parse_args()
    frame = bars(LIFECYCLE)
    frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
    line = dict(id=7, line_type='horizontal', price1=100., price2=None, time1=None, time2=None,
                symbol='BTCUSDT', interval='1d', created_at='2022-01-01T00:00:00Z')
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    flags = dashboard.feature_flags
    with (isolated('double_top', fixture=(frame, [line])), patch.object(flags, 'ENABLE_DOUBLE_TOP_SIGNALS', True),
          patch.object(flags, 'ENABLE_BREAKOUT_RETEST', True), local_server() as url, sync_playwright() as pw):
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1440, height=960), service_workers='block')
            check(page, url)
        finally:
            browser.close()


if __name__ == '__main__':
    main()
