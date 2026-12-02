"""실제 고정/최신 BTCUSDT 일봉에서 대표 날짜를 골라 Edge 차트·API·통합 패널을 대조한다."""
import argparse
from contextlib import ExitStack
import json
from unittest.mock import patch
from urllib.parse import urlsplit

import pandas as pd
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright
from requests import ConnectionError

from research.mvp_stabilization.live_check import load_prices, validate
from research.rise_response.browser.check_chart import click_day
from research.rise_response.browser.run_checks import ROOT, app, isolated, local_server
from research.unified_signals.check_browser import SOURCE_FLAGS, SOURCE_PATHS, TITLE, line
from app.services import dashboard, rapid_drop_support_history as journal, unified_signals
from triple_examples import frame_for, horizontal

STAGES = ('watch', 'structure', 'long_candidate', 'short_candidate', 'long_exit', 'conflict', 'invalidated', 'expired', 'none')
RETESTS = {'triple_bottom': 'long_candidate', 'triple_top': 'short_candidate'}
SOURCES = {'rapid_drop': 'long_candidate', 'double_bottom': 'long_candidate', 'double_top': 'short_candidate', **RETESTS}


def choose(rows):
    # 각 대표 단계와 구조 재시험의 가장 최근 사례. 같은 날은 한 번만 클릭한다.
    picks = {rows[-1]['date']: ['마지막 마감일']}
    for stage in STAGES:
        row = next((r for r in reversed(rows) if r['decision']['stage'] == stage), None)
        if row:
            picks.setdefault(row['date'], []).append(stage)
    triples = set()
    for pattern, stage in SOURCES.items():
        row = next((r for r in reversed(rows) if any(pattern in e['sources'] and e['stage'] == stage for e in r['signals'])), None)
        if row:
            picks.setdefault(row['date'], []).append(pattern)
            if pattern in RETESTS:
                triples.add(pattern)
    return picks, triples


def verify_display(panel, data):
    decision, signals = data['decision'], data['signals']
    expect(panel).to_have_attribute('data-date', data['date'])
    summary = panel.locator('dl')
    expect(summary.locator('dd').nth(0)).to_have_text(data['market']['label'])
    expect(summary.locator('dd[data-stage]')).to_have_text(decision['label'])
    expect(summary.locator('dd[data-stage]')).to_have_attribute('data-stage', decision['stage'])
    expect(summary.locator('dd').nth(2)).to_have_text(' · '.join(data['cautions']) or '해당 없음')
    details = panel.locator('details')
    if details.get_attribute('open') is None:
        details.locator('summary').click()
    for warning in data['warnings']:
        expect(panel.get_by_text(warning, exact=True)).to_be_visible()
    if decision['stage'] == 'conflict':
        assert decision['direction'] == 'neutral'
        for side in ('롱', '숏'):
            expect(details.get_by_role('list', name=f'{side} 방향 근거')).to_be_visible()
    cards = details.locator('li[data-event-id]')
    expect(cards).to_have_count(len(signals))
    by_id = {item['id']: item for item in signals}
    assert len(by_id) == len(signals) and set(decision['event_ids']) <= by_id.keys()
    for card in cards.all():
        item = by_id[card.get_attribute('data-event-id')]
        expect(card.get_by_text('원본 사건 ID · ' + ' · '.join(item['source_ids']), exact=True)).to_be_visible()
        if item['invalidation']:
            expect(card.get_by_text('무효 조건 · ' + item['invalidation'], exact=True)).to_be_visible()
        else:
            expect(card.get_by_text('무효 조건 · ', exact=False)).to_have_count(0)
    details.locator('summary').click()


def check_refresh(page, url, latest_day):
    button = page.get_by_role('button', name='데이터 새로고침')
    request_url = f'{url}/api/dashboard?refresh=true'
    selected = page.locator('aside h2 + div strong').first
    with patch.object(dashboard.pipeline, 'ensure_fresh_data', side_effect=ConnectionError('검증용 시세 조회 실패')):
        with page.expect_response(lambda r: r.url == request_url) as failed:
            button.click()
        assert failed.value.status == 503
        alert = page.get_by_role('alert')
        expect(alert).to_contain_text(latest_day)
        expect(alert).to_contain_text(failed.value.json()['detail'])
        expect(selected).to_have_text(latest_day)
    with page.expect_response(lambda r: r.url == request_url) as recovered:
        button.click()
    assert recovered.value.ok and recovered.value.json()['date_range']['max'] == latest_day
    expect(alert).to_have_count(0)
    expect(selected).to_have_text(latest_day)
    print(f'고정 시세 새로고침 503 → 200 · {latest_day} 유지 · 복구 안내 해제', flush=True)


def verify_chart(browser, frame, rows, picks, *, source, lines=()):
    synthetic = source in RETESTS
    tier = 'C' if synthetic else 'B'
    category = 'synthetic_demo' if synthetic else ('fixed_fixture' if source == 'fixed' else 'market')
    with isolated(source, fixture=(frame, lines)), ExitStack() as stack:
        flags = dashboard.feature_flags
        for flag in SOURCE_FLAGS:
            stack.enter_context(patch.object(flags, flag, False))
        stack.enter_context(patch.object(flags, 'ENABLE_UNIFIED_SIGNALS', True))
        stack.enter_context(patch.object(unified_signals, 'DATA_SOURCE', category))
        url = stack.enter_context(local_server())
        page = browser.new_page(viewport={'width': 3600, 'height': 1050}, service_workers='block')
        stack.callback(page.close)
        paths, errors = [], []

        def guard(route):
            request = route.request
            if request.url.startswith(url + '/') and request.method == 'GET':
                paths.append(urlsplit(request.url).path)
                route.continue_()
            else:
                errors.append(f'{request.method} {request.url}')
                route.abort()

        page.route('**/*', guard)
        page.on('pageerror', lambda error: errors.append(str(error)))
        with page.expect_response(lambda r: urlsplit(r.url).path == '/api/dashboard') as initial:
            page.goto(url)
        assert initial.value.ok
        candles = initial.value.json()['candles']
        days = [c['date'] for c in candles]
        assert days == frame.open_time.dt.date.astype(str).tolist()
        for key in ('open', 'high', 'low', 'close', 'volume'):
            assert [bar[key] for bar in candles] == frame[key].tolist(), (source, key)
        toggle = page.get_by_role('checkbox', name=TITLE)
        panel = page.get_by_role('region', name=TITLE)
        expect(toggle).not_to_be_checked()
        expect(panel).to_have_count(0)
        assert '/api/unified-signals' not in paths
        if source == 'fixed':
            check_refresh(page, url, days[-1])
        if synthetic:
            # HTTP 서버가 임시 저널에 부여한 실제 버전 ID로 비교한다.
            versions = journal.load_drawing_versions(as_of=frame.open_time.iloc[-1].date())['versions']
            rows = unified_signals.build_timeline(frame, versions)
        selected_rows = {r['date']: r for r in rows if r['date'] in picks}
        for index, (day, reasons) in enumerate(picks.items()):
            if index == 0 and day != days[-1]:
                click_day(page, day, days)
            with page.expect_response(lambda r: r.url == f'{url}/api/unified-signals?date={day}') as response:
                if index == 0:
                    toggle.click()
                else:
                    page.locator('canvas').first.scroll_into_view_if_needed()
                    click_day(page, day, days)
            assert response.value.ok
            data = response.value.json()
            assert data['enabled'] and data['symbol'] == 'BTCUSDT' and data['date'] == day and data['data_source'] == category
            for key in ('market', 'decision', 'cautions', 'signals'):
                assert data[key] == selected_rows[day][key], (source, day, key)
            if not synthetic:
                assert '당시 수동 도형 이력 미확인' in data['context']['levels']
            verify_display(panel, data)
            print(json.dumps(dict(source=source, tier=tier, day=day, selection=reasons, market=data['market']['label'],
                                  stage=data['decision']['stage'], decision=data['decision']['label'], cautions=data['cautions'],
                                  events=len(data['signals']), source_ids_checked=sum(len(s['source_ids']) for s in data['signals']),
                                  conditions_checked=sum(bool(s['invalidation']) for s in data['signals'])), ensure_ascii=False), flush=True)
        with page.expect_response(lambda r: urlsplit(r.url).path == '/api/dashboard/weekly') as weekly:
            page.get_by_role('radio', name='1W').click()
        assert weekly.value.ok
        week = weekly.value.json()['candles'][-1]
        expect(page.locator('aside h2 + div strong').first).to_have_text(week['date'])
        expect(panel).to_have_count(0)
        expect(toggle).to_have_count(0)
        assert paths.count('/api/unified-signals') == len(picks) and not SOURCE_PATHS.intersection(paths)
        assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', default='msedge')
    parser.add_argument('--source', choices=('fixed', 'latest', 'both'), default='both')
    args = parser.parse_args()
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    real_triples = set()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        try:
            print(f'브라우저 {args.channel} {browser.version}', flush=True)
            for source in ('fixed', 'latest') if args.source == 'both' else (args.source,):
                frame, stats = load_prices(source)
                print(json.dumps(stats, ensure_ascii=False), flush=True)
                validate(stats, latest=source == 'latest')
                rows = unified_signals.build_timeline(frame)
                picks, triples = choose(rows)
                verify_chart(browser, frame, rows, picks, source=source)
                real_triples.update(triples)
            # 실제 시세에서 확인되지 않은 트리플 넥라인 재시험만 합성 시세/도형으로 보완한다.
            for pattern in sorted(RETESTS.keys() - real_triples):
                frame = frame_for(pattern)
                frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
                level = 113. if pattern == 'triple_bottom' else 97.
                rows = unified_signals.build_timeline(frame, [horizontal(level)])
                row = next(r for r in rows if any(pattern in e['sources'] and e['stage'] == RETESTS[pattern] for e in r['signals']))
                verify_chart(browser, frame, rows, {row['date']: [pattern]}, source=pattern, lines=[line(7, level)])
        finally:
            browser.close()


if __name__ == '__main__':
    main()
