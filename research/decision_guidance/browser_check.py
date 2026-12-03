"""고정 시세 한 날짜와 합성 두 경로를 격리된 실제 Edge의 통합 안내와 대조한다."""
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def verify(panel, data):
    from app.services.unified_decisions import SOURCE_NAMES

    day = data['date']
    guidance = data['guidance']
    assert guidance['date'] == day
    expect(panel).to_have_attribute('data-date', day)
    expect(panel.locator('dd[data-stage]')).to_have_text(data['decision']['label'])
    details = panel.locator('details')
    if details.get_attribute('open') is None:
        details.locator('summary').click()
    events = {s['id']: s for s in data['signals']}
    groups = details.locator('[data-guidance-source-id]')
    expect(groups).to_have_count(len(guidance['events']))
    assert guidance['events']
    for item in guidance['events']:
        event = events[item['event_id']]
        assert item['source_id'] in event['source_ids']
        card = details.locator(f'li[data-event-id={json.dumps(event["id"])}]')
        group = card.get_by_role('group', name=SOURCE_NAMES[item['source']] + '의 후속 조건', exact=True).and_(
            card.locator(f'[data-guidance-source-id={json.dumps(item["source_id"])}]'))
        content = group.inner_text()
        for word in (item['reason'], item['summary'], item['source_id']):
            assert word in content, (day, item['source_id'], word)
        if len(event['sources']) > 1:
            if item['reference_price'] is not None:
                price = panel.page.evaluate("n => new Intl.NumberFormat('ko-KR', "
                    "{maximumSignificantDigits:17}).format(n)", item['reference_price'])
                assert f'원본 기준 가격 {price} USDT' in content
            if item['invalidation']:
                assert item['invalidation'] in content
        for tr in item['next_steps'] + item['exits']:
            assert not tr['through'] or tr['through'] in content
            assert not tr['sequence'] or tr['sequence'] in content
            for c in tr['conditions']:
                assert c['label'] in content
                if c['op']:
                    sign = {'gt': '>', 'gte': '≥', 'lt': '<', 'lte': '≤', 'eq': '='}[c['op']]
                    operand = (panel.page.evaluate("n => new Intl.NumberFormat('ko-KR', "
                        "{maximumSignificantDigits:17}).format(n)", c['value'])
                               if c['value'] is not None else c['reference'])
                    assert f'{sign} {operand}' in content, (day, c)
    if conflict := guidance['conflict']:
        candidates = {events[k]['direction'] for k in data['decision']['event_ids']
                      if events[k]['stage'] in ('long_candidate', 'short_candidate') and events[k]['status'] != 'ended'}
        expected = ('evidence_evidence', 'candidate_evidence', 'candidate_candidate')[len(candidates)]
        assert conflict['kind'] == expected
        expect(panel.locator('[data-conflict-kind]')).to_have_attribute('data-conflict-kind', expected)
        expect(panel.locator('[data-conflict-kind]')).to_have_text(conflict['label'])
        for side in ('롱', '숏'):
            row = panel.locator('dl dt', has_text=f'{side} 방향 근거').locator('..')
            expect(row).to_contain_text('다음 확인')
    else:
        ids = data['decision']['event_ids']
        sources = [e for e in guidance['events'] if ids and e['event_id'] == ids[0]]
        if sources:
            primary = next((e for e in sources if e['source_id'] == ids[0]), sources[0])
            expect(panel.locator('dl')).to_contain_text(primary['reason'])
            expect(panel.locator('dl')).to_contain_text(primary['summary'])
    assert panel.evaluate('p => p.scrollWidth <= p.clientWidth + 1')
    print(f"{day} · {data['decision']['stage']} · {guidance['conflict'] and guidance['conflict']['kind']} "
          f"· 원본 안내 {len(guidance['events'])}개", flush=True)


def run_case(browser, name, frame, lines):
    from research.integration_audit.browser_cases import check_rounded_prices
    from research.rise_response.browser.check_chart import click_day
    from research.rise_response.browser.run_checks import isolated, local_server
    from research.unified_signals.check_browser import TITLE, SOURCE_FLAGS
    from app.services import dashboard, unified_signals

    flags = dashboard.feature_flags
    with isolated(name, fixture=(frame, lines)), ExitStack() as stack:
        for flag in SOURCE_FLAGS:
            stack.enter_context(patch.object(flags, flag, False))
        for flag in ('ENABLE_UNIFIED_SIGNALS', 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS',
                     'ENABLE_ROUNDED_STRUCTURE', 'ENABLE_DECISION_GUIDANCE'):
            stack.enter_context(patch.object(flags, flag, True))
        stack.enter_context(patch.object(unified_signals, 'DATA_SOURCE', 'fixed_fixture' if name == 'fixed' else 'synthetic_demo'))
        url = stack.enter_context(local_server())
        page = browser.new_page(viewport={'width': 1366, 'height': 768}, service_workers='block', locale='ko-KR')
        stack.callback(page.close)
        errors = []
        def guard(route):
            if route.request.method == 'GET' and route.request.url.startswith(url + '/'):
                route.continue_()
            else:
                errors.append(route.request.url)
                route.abort()
        page.route('**/*', guard)
        page.on('pageerror', lambda error: errors.append(str(error)))
        days = frame.open_time.dt.strftime('%Y-%m-%d').tolist()
        last = days[-1]
        endpoint = url + '/api/unified-signals?date='
        panel = page.get_by_role('region', name=TITLE)
        def open_page():
            with page.expect_response(lambda r: r.url == endpoint + last) as got:
                page.goto(url + '/?view=observation')
            assert got.value.ok
            return got.value.json()

        print(f'{name} · Edge 1366×768', flush=True)
        data = open_page()
        verify(panel, data)
        if name == 'fixed':
            assert data['guidance']['conflict']['kind'] == 'candidate_evidence'
            with patch.object(flags, 'ENABLE_DECISION_GUIDANCE', False):
                off = open_page()
                assert {k: v for k, v in data.items() if k != 'guidance'} == off
                expect(panel.locator('dd[data-stage]')).to_have_text(off['decision']['label'])
                expect(panel.get_by_text('다음 확인', exact=True)).to_have_count(0)
                expect(panel.locator('[data-conflict-kind], [data-guidance-source-id]')).to_have_count(0)
            # 시세는 같은 고정 사본이며 출처/가상 시각만 바꿔 실제 관찰 모드 지연 처리를 확인한다.
            with patch.object(unified_signals, 'DATA_SOURCE', 'market'):
                page.clock.set_fixed_time(datetime(2022, 7, 16, tzinfo=timezone.utc))
                assert open_page()['data_source'] == 'market'
                expect(panel.get_by_role('status')).to_contain_text('마감 시세 지연')
                expect(panel.locator('[data-stage], [data-guidance-source-id]')).to_have_count(0)
        elif name == 'two_candidates':
            assert data['guidance']['conflict']['kind'] == 'candidate_candidate'
        else:
            # 실제 차트에서 마지막 봉(무효) 뒤 탐지·이탈·접촉·후보 날짜로 이동한다.
            for day in [last, *days[16:20]]:
                if day != last:
                    with page.expect_response(lambda r: r.url == endpoint + day) as got:
                        page.locator('canvas').first.scroll_into_view_if_needed()
                        click_day(page, day, days)
                    assert got.value.ok
                    data = got.value.json()
                    verify(panel, data)
                matches = [s for s in data['signals'] if s.get('rounded') and name in s['sources']]
                check_rounded_prices(name, day, frame, matches)
                event, = matches
                spec, = (s for s in data['guidance']['events'] if s['source'] == name and s['event_id'] == event['id'])
                expected = {17: ['structure'], 18: ['retest_touch', 'short_candidate'], 19: ['short_candidate'],
                            20: ['maintained'], 21: []}[int(day[-2:])]
                assert [s['stage'] for s in spec['next_steps']] == expected
                if spec['next_steps']:
                    assert all(s['through'] == event['valid_through'] for s in spec['next_steps'])
            held = []
            target = days[18]
            page.route(endpoint + target, lambda route: held.append(route), times=1)
            with page.expect_request(lambda r: r.url == endpoint + target):
                page.locator('canvas').first.scroll_into_view_if_needed()
                click_day(page, target, days)
            expect(panel.get_by_role('status')).to_be_visible()
            expect(panel.locator('[data-stage], [data-guidance-source-id]')).to_have_count(0)
            held[0].fulfill(status=503, content_type='application/json', body='{"detail":"검증용 응답 오류"}')
            expect(panel.get_by_role('alert')).to_be_visible()
            expect(panel.locator('[data-stage], [data-guidance-source-id]')).to_have_count(0)
            with page.expect_response(lambda r: r.url == endpoint + last) as recovered:
                click_day(page, last, days)
            assert recovered.value.ok
            verify(panel, recovered.value.json())
        assert not errors, errors
    with socket.socket() as probe:
        probe.settimeout(.2)
        assert probe.connect_ex(('127.0.0.1', urlsplit(url).port)) != 0
    print(f'{name} · 검증 서버 종료 확인', flush=True)


def run():
    from fastapi.staticfiles import StaticFiles
    import pandas as pd
    from research.rise_response.browser.run_checks import ROOT, app
    from research.rise_response.validation import line
    from golden_support import load_daily_df
    from rounded_examples import frame_for
    from unified_examples import opposite_candidates

    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    fixed = load_daily_df()
    fixed = fixed.loc[fixed.open_time.dt.date.astype(str) <= '2022-07-13']
    both, _ = opposite_candidates()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            print(f'Edge {browser.version}', flush=True)
            for name, frame, lines in [
                ('fixed', fixed, []), ('two_candidates', both, [line(7, 100.), line(8, 110.)]),
                ('rounded_top', frame_for('rounded_top'), [line(7, 109.)]),
            ]:
                frame = frame.assign(close_time=frame.open_time + pd.Timedelta(days=1, milliseconds=-1))
                run_case(browser, name, frame, lines)
        finally:
            browser.close()
            assert not browser.is_connected()
            print('검증 Edge 종료 확인', flush=True)


if __name__ == '__main__':
    # 앱을 import하기 전부터 독립 경로를 사용한다. isolated()가 사례마다 별도 백엔드 자료를 제공한다.
    with TemporaryDirectory(prefix='ccx-guide-check-') as directory, patch.dict(os.environ, {
        'CCX_PERSONAL_DATA_DIR': directory, 'CCX_RAPID_DROP_SUPPORT_HISTORY': str(Path(directory) / 'history.jsonl'),
    }):
        run()
