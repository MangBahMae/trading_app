"""실제 고정/최신 BTCUSDT 일봉에서 대표 날짜를 골라 Edge 차트·API·통합 패널을 대조한다."""
import argparse
from contextlib import ExitStack
import json
import socket
from unittest.mock import patch
from urllib.parse import urlsplit

import pandas as pd
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright
from requests import ConnectionError

from research.integration_audit.browser_cases import (CONFLICT_DAY, REAL_CANDLES, check_caution_day, check_fixed_conflict,
                                                      check_rounded_prices, check_scenario, scenario_inputs)
from research.mvp_stabilization.live_check import load_prices, validate
from research.rise_response.browser.check_chart import click_day
from research.rise_response.browser.run_checks import ROOT, app, isolated, local_server
from research.unified_signals.check_browser import SOURCE_FLAGS, SOURCE_PATHS, TITLE, line
from app.services import dashboard, rapid_drop_support_history as journal, unified_signals
from triple_examples import frame_for, horizontal

STAGES = ('watch', 'structure', 'long_candidate', 'short_candidate', 'long_exit', 'conflict', 'invalidated', 'expired', 'none', 'unknown')
STAGE_NAMES = dict(zip(STAGES, ('관찰', '구조 확인', '롱 후보', '숏 후보', '기존 롱 종료 주의', '충돌', '무효', '만료', '판단 없음', '미확인'), strict=True))
RETESTS = {'triple_bottom': 'long_candidate', 'triple_top': 'short_candidate'}
ROUNDED = {'rounded_bottom': 'long_candidate', 'rounded_top': 'short_candidate'}
SOURCES = {'rapid_drop': 'long_candidate', 'double_bottom': 'long_candidate', 'double_top': 'short_candidate', **RETESTS}


def choose(rows, *, rounded=False):
    # 각 대표 단계와 구조 재시험의 가장 최근 사례. 같은 날은 한 번만 클릭한다.
    picks = {rows[-1]['date']: ['마지막 마감일']}
    if any(row['date'] == CONFLICT_DAY for row in rows):
        picks.setdefault(CONFLICT_DAY, []).append('당일 지지 회복과 714봉 고점 관찰')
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
    if rounded:
        for day in REAL_CANDLES:
            if any(r['date'] == day for r in rows):
                picks.setdefault(day, []).append('반대 일봉 캔들 주의')
        for pattern, candidate in ROUNDED.items():
            for stage in ('watch', 'structure', candidate):
                row = next((r for r in reversed(rows) if any(pattern in s['sources'] and s['stage'] == stage
                                                             and s['status'] == 'new' for s in r['signals'])), None)
                if row:
                    picks.setdefault(row['date'], []).append(f'{pattern}/{stage}')
    return picks, triples


def check_explanations(details, data, display_price):
    context = data['context'].get('explanations')
    assert bool(context) == dashboard.feature_flags.ENABLE_SIGNAL_CONTEXT_EXPLANATIONS
    if not context:
        return
    for key in ('slope', 'volume'):
        expect(details).to_contain_text(context[key]['label'])
    for key, name in [('resistance', '상위 저항'), ('support', '하위 지지')]:
        item = context[key]
        if item:
            expect(details).to_contain_text(f"{name} {display_price(item['price'])} · {item['source']}")
            expect(details).to_contain_text(f"종가에서 {display_price(item['distance'])} USDT ({display_price(item['distance_pct'])}%)")
            if item['source_id']:
                expect(details).to_contain_text(f"근거 ID · {item['source_id']}")
        else:
            expect(details).to_contain_text(f'당시 확인된 {name} 없음')
    for text in context['evidence']:
        expect(details).to_contain_text(text)
    for text in set(context['cautions']) - set(data['cautions']):
        expect(details).to_contain_text('주의 · ' + text)


def check_rounded(card, item, display_price):
    shape = item.get('rounded')
    if not shape:
        return
    assert dashboard.feature_flags.ENABLE_ROUNDED_STRUCTURE and shape['pattern'] in item['sources']
    bottom = shape['pattern'] == 'rounded_bottom'
    title = '둥근 바닥' if bottom else '둥근 천장'
    group = card.get_by_role('group', name=title + ' 형성 과정')
    expect(group).to_contain_text('형성 시작 ' + shape['started_on'])
    expect(group).to_contain_text(f"최초 탐지 {shape['detected_on']} · 종가 {display_price(shape['detected_close'])}")
    expect(group).to_contain_text(f"{'상단' if bottom else '하단'} 경계 {display_price(shape['boundary_price'])} · {shape['boundary_on']}")
    expect(group).to_contain_text('이 단계의 발행 종가 ' + display_price(shape['issued_close']))
    expect(group).to_contain_text('구조 ID · ' + shape['structure_id'])
    if shape['confirmed_on']:
        expect(group).to_contain_text(f"경계 종가 {'돌파' if bottom else '이탈'} 확인 {shape['confirmed_on']}")
    if shape['retest_on']:
        expect(card).to_contain_text('재시험일 ' + shape['retest_on'])
    for phase in shape['phases']:
        expect(group).to_contain_text(f"{phase['start_on']} ~ {phase['end_on']} · {display_price(phase['start_price'])} → "
                                      f"{display_price(phase['end_price'])} ({display_price(phase['change_pct'])}%)")
    if item['related_ids']:
        expect(card).to_contain_text('연결 사건 ID · ' + ' · '.join(item['related_ids']))


def verify_display(panel, data):
    decision, signals = data['decision'], data['signals']
    expect(panel).to_have_attribute('data-date', data['date'])
    expect(panel.locator('time')).to_have_text(data['date'])
    summary = panel.locator('dl')
    expect(summary.locator('dd').nth(0)).to_have_text(data['market']['label'])
    expect(summary.locator('dd[data-stage]')).to_have_text(decision['label'])
    expect(summary.locator('dd[data-stage]')).to_have_attribute('data-stage', decision['stage'])
    expect(summary.locator('dd').nth(2)).to_have_text(' · '.join(data['cautions']) or '해당 없음')
    by_id = {item['id']: item for item in signals}
    def timing(item):
        status = {'new': '신규', 'maintained': '유지', 'ended': '종료'}[item['status']]
        age = (pd.Timestamp(data['date']) - pd.Timestamp(item['occurred_on'])).days
        assert age >= 0
        return f"{status} · {item['occurred_on']} {'종료' if item['status'] == 'ended' else '발행'} · {age}봉 경과"

    if decision['stage'] not in ('conflict', 'unknown') and decision['event_ids']:
        primary = by_id[decision['event_ids'][0]]
        expect(summary.get_by_text(timing(primary), exact=True)).to_be_visible()
    if decision['stage'] == 'none':
        expect(summary.get_by_text('판단 이유')).to_be_visible()
    details = panel.locator('details')
    if details.get_attribute('open') is None:
        details.locator('summary').click()
    if decision['stage'] == 'unknown':
        expect(summary.get_by_text('보류 이유')).to_be_visible()
    for warning in data['warnings']:
        expect(panel).to_contain_text(warning)
    if decision['stage'] == 'conflict':
        assert decision['direction'] == 'neutral'
        for direction, side in [('long', '롱'), ('short', '숏')]:
            expect(details.get_by_role('list', name=f'{side} 방향 근거')).to_be_visible()
            primary = next(by_id[key] for key in decision['event_ids'] if by_id[key]['direction'] == direction)
            group = summary.locator('dt', has_text=f'{side} 방향 근거').locator('..')
            expect(group).to_contain_text(primary['label'])
            expect(group).to_contain_text(f"{STAGE_NAMES[primary['stage']]} · {timing(primary)}")
    cards = details.locator('li[data-event-id]')
    expect(cards).to_have_count(len(signals))
    assert len(by_id) == len(signals) and set(decision['event_ids']) <= by_id.keys()
    for heading in ('지지·저항선, 존, 추세선', '기울기', 'EMA, 캔들패턴, 거래량', '차트 구조'):
        expect(details.get_by_role('heading', name=heading, exact=True)).to_be_visible()
    format_price = "v => new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 6}).format(v)"
    def display_price(value):
        return panel.page.evaluate(format_price, value)

    check_explanations(details, data, display_price)
    for swing in data['context']['swing_slopes']:
        name = '고점' if swing['kind'] == 'high' else '저점'
        rate = swing['price_per_bar']
        direction = '상승' if rate > 0 else '하락' if rate < 0 else '수평'
        number = panel.page.evaluate(format_price, rate)
        expect(details).to_contain_text(f"{name} 기울기 · {direction} {number} USDT/봉 ({swing['bars']}봉)")
    for level in data['context']['levels']:
        expect(details).to_contain_text(level)
    for card in cards.all():
        item = by_id[card.get_attribute('data-event-id')]
        check_rounded(card, item, display_price)
        expect(card).to_contain_text(f"{STAGE_NAMES[item['stage']]} · {timing(item)}")
        expect(card.get_by_text('원본 사건 ID · ' + ' · '.join(item['source_ids']), exact=True)).to_be_visible()
        if item['reference_price'] is not None:
            number = panel.page.evaluate(format_price, item['reference_price'])
            expect(card.get_by_text('기준 가격 ' + number, exact=True)).to_be_visible()
        if item['id'] in data['context'].get('explanations', {}).get('single_bar_ids', []):
            expect(card.get_by_text('당일 마감에만 표시하는 관찰', exact=True)).to_be_visible()
            expect(card.get_by_text('원본에 고정 기한 없음', exact=False)).to_have_count(0)
        elif item['valid_through']:
            expect(card.get_by_text(f"유효 기한 {item['valid_through']} 마감까지", exact=True)).to_be_visible()
        elif item['status'] == 'maintained' and item['stage'] != 'none':
            expect(card.get_by_text('선택일에도 유지 · 원본에 고정 기한 없음', exact=True)).to_be_visible()
        if item.get('retest_on'):
            expect(card.get_by_text('재시험일 ' + item['retest_on'], exact=True)).to_be_visible()
        condition = '관찰 해제 조건 · ' if item['stage'] == 'watch' else '무효 조건 · '
        if item['invalidation']:
            expect(card.get_by_text(condition + item['invalidation'], exact=True)).to_be_visible()
        else:
            expect(card.get_by_text(condition, exact=False)).to_have_count(0)
    assert panel.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
    details.locator('summary').click()


def check_refresh(page, url, latest_day, panel=None):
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
        if panel is not None:
            expect(panel.get_by_text('시세 갱신 실패 · 통합 판단 보류')).to_be_visible()
            expect(panel.locator('[data-stage]')).to_have_count(0)
    with page.expect_response(lambda r: r.url == request_url) as recovered:
        button.click()
    assert recovered.value.ok and recovered.value.json()['date_range']['max'] == latest_day
    expect(alert).to_have_count(0)
    expect(selected).to_have_text(latest_day)
    if panel is not None:
        expect(panel).to_have_attribute('data-date', latest_day)
    print(f'시세 새로고침 503 → 200 · {latest_day} 유지 · 복구 안내 해제', flush=True)


def check_observation(page, url, days, rows, source):
    # 운영 길이 데이터에서 전체 조회 이력을 유지하고 화면의 3M 도구로 최근 봉을 선택한다.
    width, height = (1366, 768) if source == 'fixed' else (1920, 1080)
    page.set_viewport_size({'width': width, 'height': height})
    endpoint = f'{url}/api/unified-signals?date='
    last = days[-1]
    with page.expect_response(lambda r: r.url == endpoint + last) as first:
        page.goto(url + '/?view=observation')
    assert first.value.ok
    panel = page.get_by_role('region', name=TITLE)
    toggle = page.get_by_role('checkbox', name=TITLE)
    expect(toggle).to_be_checked()
    expect(panel).to_have_attribute('data-date', last)
    expect(panel.locator('details summary')).to_be_in_viewport()
    verify_display(panel, first.value.json())
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert panel.evaluate('e => e.scrollWidth <= e.clientWidth + 1')
    check_refresh(page, url, last, panel)
    page.get_by_role('radio', name='최근 3개월').click()
    recent = days[-91:]
    target = next((r['date'] for r in reversed(rows[-91:-1]) if r['decision']['stage'] != rows[-1]['decision']['stage']), days[-2])
    held = []
    page.route(endpoint + target, lambda route: held.append(route), times=1)
    with page.expect_request(lambda r: r.url == endpoint + target):
        click_day(page, target, recent)
    expect(panel.get_by_role('status')).to_be_visible()
    expect(panel.locator('[data-stage]')).to_have_count(0)
    with page.expect_response(lambda r: r.url == endpoint + target) as selected:
        held[0].fallback()
    assert selected.value.ok
    verify_display(panel, selected.value.json())
    with page.expect_response(lambda r: urlsplit(r.url).path == '/api/dashboard/weekly') as weekly:
        page.get_by_role('radio', name='1W').click()
    assert weekly.value.ok
    expect(panel).to_have_count(0)
    with page.expect_response(lambda r: r.url == endpoint + target):
        page.get_by_role('radio', name='1D').click()
    expect(panel).to_have_attribute('data-date', target)
    with page.expect_response(lambda r: r.url == endpoint + last):
        page.reload()
    expect(panel).to_have_attribute('data-date', last)
    if source == 'latest':
        # 다음 UTC 마감 후 절전에서 돌아온 브라우저. 시세와 서버 시간을 변경하지 않는다.
        tomorrow = pd.Timestamp(last, tz='UTC') + pd.Timedelta(days=2, minutes=1)
        page.clock.set_fixed_time(tomorrow.to_pydatetime())
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(panel.get_by_role('status')).to_contain_text('마감 시세 지연')
        expect(panel.locator('[data-stage]')).to_have_count(0)
        page.get_by_role('radio', name='최근 3개월').click()
        with page.expect_response(lambda r: r.url == endpoint + target):
            click_day(page, target, recent)
        expect(panel.get_by_role('status')).to_contain_text('선택한 과거 일봉의 판단')
        expect(panel.locator('[data-stage]')).to_be_visible()
    else:
        expect(panel.get_by_text('마감 시세 지연', exact=False)).to_have_count(0)
    toggle.click()
    expect(panel).to_have_count(0)
    print(f'실사용 자동 요약 · {width}×{height} · {last} → {target} · 주봉 복귀·페이지 갱신·OFF 확인', flush=True)


def verify_chart(browser, frame, rows, picks, *, source, lines=()):
    synthetic = source not in ('fixed', 'latest')
    tier = 'C' if synthetic else 'B'
    category = 'synthetic_demo' if synthetic else ('fixed_fixture' if source == 'fixed' else 'market')
    with isolated(source, fixture=(frame, lines)), ExitStack() as stack:
        flags = dashboard.feature_flags
        for flag in SOURCE_FLAGS:
            stack.enter_context(patch.object(flags, flag, False))
        stack.enter_context(patch.object(flags, 'ENABLE_UNIFIED_SIGNALS', True))
        stack.enter_context(patch.object(unified_signals, 'DATA_SOURCE', category))
        url = stack.enter_context(local_server())
        # 수년치 시세는 넓은 차트로 개별 봉을 고르고, 짧은 구조 사례는 실제 사용 크기로 직접 클릭한다.
        width, height = {'rounded_bottom': (1366, 768), 'rounded_top': (1920, 1080)}.get(source, (3600, 1050))
        page = browser.new_page(viewport={'width': width, 'height': height}, service_workers='block')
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
            if day == days[0]:
                # 전체 기간 보기에서 첫 봉 중심이 캔버스 경계에 걸릴 수 있다.
                box = page.locator('canvas').first.bounding_box()
                x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] * .6
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x + 64, y, steps=8)
                page.mouse.up()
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
                if day == CONFLICT_DAY:
                    check_fixed_conflict(data, frame, explanations=flags.ENABLE_SIGNAL_CONTEXT_EXPLANATIONS)
                if day in REAL_CANDLES and flags.ENABLE_SIGNAL_CONTEXT_EXPLANATIONS:
                    check_caution_day(data, frame)
            elif source not in RETESTS and source not in ROUNDED:
                check_scenario(source, data, frame)
            verify_display(panel, data)
            rounded = [s for s in data['signals'] if s.get('rounded')]
            if source in ROUNDED:
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                matches = [s for s in rounded if source in s['sources']]
                check_rounded_prices(source, day, frame, matches)
                if '탐지 전' in reasons:
                    assert not matches
                else:
                    assert len(matches) == 1 and matches[0]['stage'] in reasons, (source, day, reasons, matches)
                    if matches[0]['stage'] == ROUNDED[source]:
                        assert len(matches[0]['source_ids']) > 1 and len(matches[0]['sources']) > 1, (source, day, matches)
            print(json.dumps(dict(source=source, tier=tier, day=day, selection=reasons, market=data['market']['label'],
                                  stage=data['decision']['stage'], decision=data['decision']['label'], cautions=data['cautions'],
                                  rounded=[(s['rounded']['pattern'], s['stage'], len(s['sources'])) for s in rounded],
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
        if not synthetic:
            check_observation(page, url, days, rows, source)
            assert not SOURCE_PATHS.intersection(paths)
        assert not errors, errors
    # 생성한 임시 서버에만 재접속하여 컨텍스트 종료 후 포트가 닫혔는지 검사한다.
    port = urlsplit(url).port
    with socket.socket() as probe:
        probe.settimeout(.2)
        assert probe.connect_ex(('127.0.0.1', port)) != 0, (source, port)
    print(f'격리 서버 종료 확인 · {source} · {port}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', default='msedge')
    parser.add_argument('--source', choices=('fixed', 'latest', 'both'), default='both')
    parser.add_argument('--plan-completion', action='store_true', help='둥근 구조 및 확대 설명을 켜고 합성 양방향도 비교')
    args = parser.parse_args()
    app.mount('/', StaticFiles(directory=ROOT / 'frontend/dist', html=True))
    real_triples = set()
    with sync_playwright() as pw, ExitStack() as flags:
        for name in ('ENABLE_ROUNDED_STRUCTURE', 'ENABLE_SIGNAL_CONTEXT_EXPLANATIONS'):
            flags.enter_context(patch.object(dashboard.feature_flags, name, args.plan_completion))
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        try:
            print(f'브라우저 {args.channel} {browser.version}', flush=True)
            for source in ('fixed', 'latest') if args.source == 'both' else (args.source,):
                frame, stats = load_prices(source)
                print(json.dumps(stats, ensure_ascii=False), flush=True)
                validate(stats, latest=source == 'latest')
                rows = unified_signals.build_timeline(frame)
                picks, triples = choose(rows, rounded=args.plan_completion)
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
            if args.plan_completion:
                for source, frame, lines, picks in scenario_inputs():
                    frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
                    verify_chart(browser, frame, [], picks, source=source, lines=lines)
                from rounded_examples import frame_for as rounded_frame
                for pattern, level in [('rounded_bottom', 111.), ('rounded_top', 109.)]:
                    frame = rounded_frame(pattern)
                    if 'close_time' not in frame:
                        frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
                    rows = unified_signals.build_timeline(frame, [horizontal(level)])
                    picks = {'2022-01-16': ['탐지 전']}
                    for row in rows:
                        for event in row['signals']:
                            if pattern in event['sources'] and event['status'] != 'maintained':
                                picks.setdefault(row['date'], []).append(event['stage'])
                    held = '2022-01-20' if pattern == 'rounded_bottom' else '2022-01-19'
                    picks.setdefault(held, []).append('long_candidate' if pattern == 'rounded_bottom' else 'structure')
                    covered = {stage for choices in picks.values() for stage in choices}
                    assert {'watch', 'structure', ROUNDED[pattern], 'invalidated'} <= covered, (pattern, covered)
                    verify_chart(browser, frame, rows, picks, source=pattern, lines=[line(7, level)])
                    # 넥라인을 넘지 못한 관찰이 마지막 유효일 다음에 실제 만료 카드로 바뀌는지 확인한다.
                    waiting = rounded_frame(pattern, [(106.5, 107., 105., 106.5)] * 13)
                    waiting['close_time'] = waiting.open_time + pd.Timedelta(days=1, milliseconds=-1)
                    waiting_rows = unified_signals.build_timeline(waiting, [horizontal(level)])
                    verify_chart(browser, waiting, waiting_rows, {waiting_rows[-2]['date']: ['watch'], waiting_rows[-1]['date']: ['expired']},
                                 source=pattern, lines=[line(7, level)])
        finally:
            browser.close()
            assert not browser.is_connected()
            print('검증용 Edge 연결 종료 확인', flush=True)


if __name__ == '__main__':
    main()
