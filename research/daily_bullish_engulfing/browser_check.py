"""실제 Edge에서 고정 마감일의 장악형과 지지 원본을 일봉 통합 API에 대조한다."""
from contextlib import ExitStack
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright


def check_day(panel, payload, mode):
    day = payload['date']
    result = payload['daily_bullish_engulfing']
    market_summary = panel.locator('dl')
    expect(panel).to_have_attribute('data-date', day)
    expect(market_summary.locator('[data-stage]')).to_have_text(payload['decision']['label'])
    for warning in payload['cautions']:
        expect(market_summary).to_contain_text(warning)
    details = panel.locator('details')
    if details.get_attribute('open') is None:
        details.locator('summary').click()
    marker = market_summary.locator('[data-engulfing-mode]')
    if mode == 'carried':
        assert not result['classification']
        expect(marker).to_have_count(0)
        carried = [(s, e) for s in payload['signals'] if s['status'] == 'maintained' and s['stage'] == 'long_candidate'
                   for e in s.get('bullish_engulfing', ()) if e['shape']['occurred_on'] < day]
        assert carried, day
        for event, evidence in carried:
            card = details.locator('[data-event-id]').filter(has=panel.page.get_by_text(
                '대표 사건 ID · ' + event['id'], exact=True))
            expect(card).to_contain_text('유지 · ')
            expect(card.get_by_role('group', name=evidence['shape']['occurred_on'] + ' 상승 장악형 근거')).to_be_visible()
        return
    assert result['classification'] == mode and result['shape']['occurred_on'] == day, (day, mode, result['classification'])
    expect(marker).to_have_attribute('data-engulfing-mode', mode)
    group = details.get_by_role('group', name=day + ' 상승 장악형 근거', exact=True)
    def price(value):
        return panel.page.evaluate("v => new Intl.NumberFormat('ko-KR', {maximumSignificantDigits:17}).format(v)", value)
    a, b = (result['shape'][key] for key in ('previous', 'current'))
    assert a['close'] < a['open'] and b['close'] > b['open']
    assert b['open'] <= a['close'] and b['close'] >= a['open'] and (b['open'] < a['close'] or b['close'] > a['open'])
    for bar in (a, b):
        expect(group).to_contain_text(bar['date'])
        expect(group).to_contain_text('시가 {} · 고가 {} · 저가 {} · 종가 {}'.format(
            *(price(bar[k]) for k in ('open', 'high', 'low', 'close'))))
        expect(group).to_contain_text('몸통 {} ~ {} USDT'.format(price(bar['body_low']), price(bar['body_high'])))
    if result['manual_history'] == 'unknown':
        expect(group).to_contain_text('당시 수동 도형 이력 미확인')
    if mode == 'shape_only':
        assert not result['reactions']
        expect(group).to_contain_text('모양만으로 후속 진입 조건을 확정하지 않음')
    signals = {s['id']: s for s in payload['signals']}
    for reaction in result['reactions']:
        element = group.locator('[data-engulfing-reaction-id]').all()
        source, = (node for node in element if node.get_attribute('data-engulfing-reaction-id') == reaction['id'])
        expect(source).to_contain_text('접촉 확인')
        expect(source).to_contain_text('종가 ' + price(reaction['close']) + ' USDT')
        for key in ('version_id', 'structure_id', 'attempt_id', 'anchor_id'):
            if reaction[key]:
                expect(source).to_contain_text(reaction[key])
        for source_id in reaction['source_event_ids']:
            expect(source).to_contain_text(source_id)
        for identity in reaction['linked_event_ids']:
            expect(source).to_contain_text(identity)
            assert any(e['shape']['occurred_on'] == day for e in signals[identity]['bullish_engulfing'])
    if mode == 'candidate_evidence':
        assert any(signals[i]['stage'] == 'long_candidate'
                   for r in result['reactions'] for i in r['linked_event_ids'])
    if day == '2024-01-08':
        assert payload['decision']['stage'] == 'conflict'
        expect(market_summary).to_contain_text('숏 방향 근거')
        expect(market_summary).to_contain_text('롱 방향 근거')
    assert panel.evaluate('p => p.scrollWidth <= p.clientWidth + 1')


def check_case(browser, name, frame, drawings, checks):
    from app.services import dashboard, unified_signals
    from research.rise_response.browser.check_chart import click_day
    from research.rise_response.browser.run_checks import isolated, local_server
    from research.unified_signals.check_browser import TITLE

    days = frame.open_time.dt.strftime('%Y-%m-%d').tolist()
    with isolated(name, fixture=(frame, drawings)), ExitStack() as stack:
        stack.enter_context(patch.multiple(dashboard.feature_flags, ENABLE_UNIFIED_SIGNALS=True,
            ENABLE_BREAKOUT_RETEST=True, ENABLE_SIGNAL_CONTEXT_EXPLANATIONS=True, ENABLE_DECISION_GUIDANCE=True,
            ENABLE_ROUNDED_STRUCTURE=True, ENABLE_DAILY_BULLISH_ENGULFING=True))
        stack.enter_context(patch.object(unified_signals, 'DATA_SOURCE', 'fixed_fixture' if name == 'fixed' else 'synthetic_demo'))
        url = stack.enter_context(local_server())
        page = browser.new_page(locale='ko-KR', viewport={'width': 1366, 'height': 768}, service_workers='block')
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
        panel = page.get_by_role('region', name=TITLE)
        for index, (day, mode) in enumerate(checks):
            endpoint = url + '/api/unified-signals?date=' + day
            with page.expect_response(lambda r: r.url == endpoint, timeout=60000) as selected:
                if index == 0:
                    assert day == days[-1]
                    page.goto(url + '/?view=observation')
                else:
                    page.get_by_role('radio', name='최근 3개월').click()
                    page.locator('canvas').first.scroll_into_view_if_needed()
                    click_day(page, day, days[-91:])
            assert selected.value.ok
            result = selected.value.json()
            assert result['date'] == day and result['enabled']
            if mode == 'no_shape':
                expect(panel).to_have_attribute('data-date', day)
                assert result['daily_bullish_engulfing']['shape']['status'] != 'detected'
                expect(panel.locator('[data-engulfing-mode]')).to_have_count(0)
            else:
                check_day(panel, result, mode)
            print(f'{name} · {day} · {mode} · {result["decision"]["stage"]}', flush=True)
        assert not errors, errors


def run():
    import pandas as pd
    from fastapi.staticfiles import StaticFiles
    from research.rise_response.browser.run_checks import ROOT, app
    from research.rise_response.validation import line
    from golden_support import load_daily_df
    from test_breakout_retest_engine import bars
    from test_engulfing_integration import RETEST

    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    fixed = load_daily_df()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            print(f'Edge {browser.version} · 1366×768', flush=True)
            for day, mode in [('2022-01-11', 'shape_only'), ('2022-04-18', 'support_watch'),
                              ('2023-12-18', 'support_watch'), ('2024-01-08', 'support_watch')]:
                history = fixed.loc[fixed.open_time.dt.strftime('%Y-%m-%d') <= day]
                previous = history.open_time.iloc[-2].date().isoformat()
                check_case(browser, 'fixed', history, [], [(day, mode), (previous, 'no_shape')])
            # 고정 자료에서 후보에 연결된 날은 0개다. 관찰 당시부터 알려진 합성 존을 사용한다.
            frame = bars(RETEST)
            frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
            zone = dict(line(7, 102.), line_type='zone', price2=100., time1='2022-01-01', time2='2022-01-31')
            check_case(browser, 'candidate', frame, [zone], [('2022-01-04', 'carried'),
                       ('2022-01-03', 'candidate_evidence'), ('2022-01-02', 'no_shape')])
        finally:
            browser.close()
            assert not browser.is_connected()
            print('검증 서버와 Edge 종료', flush=True)


if __name__ == '__main__':
    with TemporaryDirectory(prefix='ccx-engulf-screen-') as directory, patch.dict(os.environ, {
        'CCX_PERSONAL_DATA_DIR': directory, 'CCX_RAPID_DROP_SUPPORT_HISTORY': str(Path(directory) / 'history.jsonl'),
    }):
        run()
