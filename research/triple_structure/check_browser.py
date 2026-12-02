"""빌드한 일봉 화면에서 합성 트리플바텀·트리플탑의 선택일과 원본 ID를 대조한다."""
import argparse
from unittest.mock import patch
from urllib.parse import urlsplit

import pandas as pd
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright

from research.rise_response.browser.check_chart import click_day
from research.rise_response.browser.run_checks import ROOT, app, isolated, local_server
from app.services import dashboard
from triple_examples import frame_for

TITLE = '트리플바텀·트리플탑 · 실험'


def check(page, url, pattern):
    top = pattern == 'triple_top'
    stage_days = [(20, 'invalidated'), (8, None), (13, 'watch'), (15, 'confirmed')]
    if top:
        stage_days.append((17, 'confirmed'))  # 아래쪽에서 접촉하고 전일보다 낮게 마감하기 전
    stage_days.append((18 if top else 17, 'candidate'))
    requests, errors = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def local_get(route):
        request = route.request
        if request.method == 'GET' and request.url.startswith(url + '/'):
            requests.append(request.url)
            route.continue_()
        else:
            errors.append(f'허용 범위 밖 요청 {request.method} {request.url}')
            route.abort()

    page.route('**/*', local_get)
    with page.expect_response(lambda r: urlsplit(r.url).path == '/api/dashboard') as dashboard_response:
        page.goto(url)
    assert dashboard_response.value.ok
    days = [c['date'] for c in dashboard_response.value.json()['candles']]
    toggle = page.get_by_role('checkbox', name=TITLE)
    expect(toggle).not_to_be_checked()
    assert not any('/api/triple-structure?' in r for r in requests)
    panel = page.get_by_role('region', name=TITLE)
    for index, (number, kind) in enumerate(stage_days):
        day = f'2022-01-{number:02d}'
        with page.expect_response(lambda r: r.url == f'{url}/api/triple-structure?date={day}') as selected:
            if index == 0:
                toggle.click()
            else:
                page.locator('canvas').first.scroll_into_view_if_needed()
                click_day(page, day, days)
        assert selected.value.ok
        data = selected.value.json()
        assert data['enabled'] and data['date'] == day and data['data_source'] == 'synthetic_demo'
        expect(panel).to_have_attribute('data-date', day)
        signals = [s for s in data['signals'] if s['pattern'] == pattern]
        if kind is None:
            assert not signals  # 두 번째 시험까지 트리플 관찰 없음
            print(f'{pattern}  {day}  세 번째 시험 전')
            continue
        signal, = signals
        assert signal['kind'] == kind
        expect(panel.get_by_text(signal['label'], exact=True)).to_be_visible()
        if top and number == 15:
            expect(panel.get_by_text(signal['long_exit']['label'], exact=True)).to_be_visible()
        if kind == 'candidate':
            source_kind = 'short_candidate' if top else 'long_candidate'
            breakout_toggle = page.get_by_role('checkbox', name='돌파·재시험 · 실험')
            with page.expect_response(lambda r: r.url == f'{url}/api/breakout-retest?date={day}') as original:
                breakout_toggle.click()
            assert original.value.ok
            source, = [e for e in original.value.json()['events'] if e['type'] == source_kind]
            assert signal['linked_event_id'] == source['id'] and signal['publication'] == 'linked'
            assert not [e for e in data['events'] if e['pattern'] == pattern]
            notice = panel.get_by_text('같은 판단은 돌파·재시험 패널에 표시했습니다.', exact=False)
            expect(notice).to_be_visible()
            expect(notice).to_contain_text('트리플탑 숏 후보' if top else '트리플바텀 롱 후보')
            expect(panel.get_by_text(signal['label'], exact=True)).to_have_count(0)
            emphasis = page.locator('strong:visible').and_(page.get_by_text(source['label'], exact=True))
            expect(emphasis).to_have_count(1)
            expect(page.get_by_role('list', name='선택일 돌파·재시험').get_by_text(source['label'], exact=True)).to_be_visible()
            breakout_toggle.click()
            expect(panel.get_by_text(signal['label'], exact=True)).to_be_visible()
        print(f"{pattern}  {day}  {signal['label']}  {signal['publication']}")
    page.get_by_role('radio', name='1W').click()
    expect(panel).to_have_count(0)
    expect(toggle).to_have_count(0)
    assert sum('/api/triple-structure?' in r for r in requests) == len(stage_days)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', help='설치된 브라우저 채널. 생략하면 Playwright Chromium 사용')
    args = parser.parse_args()
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    flags = dashboard.feature_flags
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        try:
            for pattern, level in [('triple_bottom', 113.), ('triple_top', 97.)]:
                frame = frame_for(pattern)
                frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
                line = dict(id=7, line_type='horizontal', price1=level, price2=None, time1=None, time2=None,
                            symbol='BTCUSDT', interval='1d', created_at='2022-01-01T00:00:00Z')
                with (isolated(pattern, fixture=(frame, [line])), patch.object(flags, 'ENABLE_TRIPLE_STRUCTURE_SIGNALS', True),
                      patch.object(flags, 'ENABLE_BREAKOUT_RETEST', True), local_server() as url):
                    page = browser.new_page(viewport=dict(width=1440, height=960), service_workers='block')
                    try:
                        check(page, url, pattern)
                    finally:
                        page.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
