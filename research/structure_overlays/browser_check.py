"""격리한 FastAPI와 실제 Edge에서 구조의 원본 ID 및 차트 캔버스 픽셀을 대조한다."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright


def ink_pixels(canvas):
    # 가격축 폭이 확대 후 자동 조정돼도 선 자체를 검사한다. 차트 배경 위 선의 혼합색만 센다.
    canvas.page.mouse.move(0, 0)
    canvas.page.evaluate('() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))')
    return canvas.evaluate("""c => {
      const data = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
      const colors = [[255,101,108], [220,227,236]];
      return colors.map(([r,g,b]) => {
        let pixels = 0;
        for (let i = 0; i < data.length; i += 4) {
          const alpha = (data[i] - 19) / (r - 19);
          if (alpha < .25 || alpha > 1 || Math.abs(data[i+1] - (23 + alpha*(g-23))) > 2 ||
              Math.abs(data[i+2] - (34 + alpha*(b-34))) > 2) continue;
          pixels++;
        }
        return pixels;
      });
    }""")


def check_case(browser, frame, pattern, *, fixture, enabled=True, screenshot=None, viewport=False,
               baseline=False, contracts=None, historical_day=None):
    from app.services import dashboard, unified_signals
    from research.rise_response.browser.check_chart import click_day
    from research.rise_response.browser.run_checks import isolated, local_server
    from research.unified_signals.check_browser import TITLE
    from research.structure_overlays import viewport as geometry

    days = frame.open_time.dt.strftime('%Y-%m-%d').tolist()
    day = historical_day or days[-1]
    with isolated(fixture, fixture=(frame, [])), ExitStack() as stack:
        stack.enter_context(patch.multiple(dashboard.feature_flags, ENABLE_UNIFIED_SIGNALS=True,
            ENABLE_BREAKOUT_RETEST=True, ENABLE_ROUNDED_STRUCTURE=True, ENABLE_DECISION_GUIDANCE=True,
            ENABLE_SIGNAL_CONTEXT_EXPLANATIONS=True, ENABLE_STRUCTURE_OVERLAYS=enabled))
        stack.enter_context(patch.object(unified_signals, 'DATA_SOURCE',
                                        'fixed_fixture' if fixture == 'fixed' else 'synthetic_demo'))
        url = stack.enter_context(local_server())
        page = browser.new_page(locale='ko-KR', viewport={'width': 1366, 'height': 768}, service_workers='block')
        stack.callback(page.close)
        errors = []

        def local_read(route):
            if route.request.method == 'GET' and route.request.url.startswith(url + '/'):
                route.continue_()
            else:
                errors.append(route.request.url)
                route.abort()
        page.route('**/*', local_read)
        page.on('pageerror', lambda error: errors.append(str(error)))
        api = url + '/api/unified-signals?date='
        with page.expect_response(lambda r: r.url == api + days[-1], timeout=60000) as response:
            page.goto(url + '/?view=observation')
        if historical_day:
            page.get_by_role('radio', name='최근 3개월').click()
            with page.expect_response(lambda r: r.url == api + day, timeout=60000) as response:
                click_day(page, day, days[-91:])
            page.get_by_role('radio', name='전체', exact=True).click()
        assert response.value.ok
        result = response.value.json()
        if contracts is not None:
            # 판정·가격·기한 등 모든 기존 필드를 포함한다. 추가된 시각화 창만 제외한다.
            old_fields = dict(result, structure_overlays=[
                {k: v for k, v in s.items() if k != 'annotation_curves'} for s in result['structure_overlays']])
            contracts[pattern + '/' + day] = hashlib.sha256(json.dumps(
                old_fields, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        panel = page.get_by_role('region', name=TITLE)
        expect(panel).to_have_attribute('data-date', day)
        key = page.get_by_role('group', name='차트 구조')
        toggle = page.get_by_role('checkbox', name='구조 보기', exact=True)
        if not enabled:
            assert 'structure_overlays' not in result
            expect(key).to_have_count(0)
            expect(toggle).to_have_count(0)
            assert not errors, errors
            print('OFF · 기존 응답과 차트 표시 확인', flush=True)
            return

        item, = [s for s in result['structure_overlays'] if s['pattern'] == pattern]
        expect(toggle).to_be_checked()
        menu = page.get_by_text('실험 패널', exact=True)
        expect(menu).to_be_visible()
        assert menu.locator('..').get_attribute('open') is None
        if not item['active']:
            assert key.count() == 0 or key.get_attribute('data-event-id') != item['event_id']
            if key.count() == 0:
                assert ink_pixels(page.locator('canvas').first)[0] == 0
        panel.get_by_text('판정 근거와 원본 사건', exact=True).click()
        card = panel.locator('[data-event-id]').filter(has=page.get_by_text('대표 사건 ID · ' + item['event_id'], exact=True))
        choice = card.get_by_role('button', name='차트에서 보기')
        if choice.get_attribute('aria-pressed') != 'true':
            choice.click()
        expect(key).to_have_attribute('data-event-id', item['event_id'])
        expect(key).to_have_attribute('data-stage', item['stage'])
        expect(choice).to_have_attribute('aria-pressed', 'true')
        canvas = page.locator('canvas').first
        key.get_by_role('button', name='구간 확대').click()
        canvas.scroll_into_view_if_needed()
        focus_bounds = geometry.focused_curve_bounds(page, canvas) if not baseline and (viewport or historical_day) else None
        if historical_day:
            _, bounds = focus_bounds
            curve_height = max(b[3] for b in bounds) - min(b[2] for b in bounds)
            # 선택일 이후 10배 고가를 가격축에 포함하면 이 사례의 두 바닥이 납작해진다.
            assert curve_height > canvas.bounding_box()['height'] * .08, ('미래 봉에 눌린 과거 구조', curve_height)
            assert all(p['date'] <= day for c in item['annotation_curves'] for p in c['samples'])
            # 각 주석의 실제 픽셀 범위를 따라가며 이미 그려진 봉의 날짜를 직접 읽는다.
            box = canvas.bounding_box()
            legend_day = page.get_by_test_id('chart-legend-ohlc').locator('span').first
            for curve, (left, right, _, _) in zip(item['annotation_curves'], bounds, strict=True):
                points = curve['samples']
                for i, point in enumerate(points):
                    x = left + (right-left)*i/(len(points)-1)
                    page.mouse.move(box['x']+x, box['y']+box['height']*.5)
                    expect(legend_day).to_have_text(point['date'])
            assert not errors, errors
            print(f'합성 급등봉 직전 고정 더블바텀 {day} 구간 확대 · 곡선 높이 {curve_height}px', flush=True)
            return focus_bounds
        bounds, label = canvas.bounding_box(), key.bounding_box()
        assert bounds['width'] > 550 and bounds['height'] > 275, bounds
        assert label['width'] < bounds['width'] * .65 and label['height'] < bounds['height'] * .15, label
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        for width, height in [(1920, 1080), (1366, 768)]:
            page.set_viewport_size({'width': width, 'height': height})
            key.get_by_role('button', name='구간 확대').click()
            canvas.scroll_into_view_if_needed()
            geometry.frames(page)
            if screenshot:
                folder = screenshot / f'{width}x{height}'
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / (pattern + '-' + day + '.png')))
            # 종료 사건의 약한 점선은 기본 숨김과 명시적 선택·토글로 따로 확인한다.
            if not baseline and item['active']:
                geometry.check_curves(page, canvas, toggle, item, frame)
        if baseline:
            assert not errors, errors
            print(f'기존 화면 · {pattern} · {day}', flush=True)
            return
        if viewport:
            geometry.check_manual_refocus(page, canvas, toggle, screenshot)
            geometry.check_viewport(page, canvas, toggle, item, frame)

        both = ink_pixels(canvas)
        neckline = page.get_by_role('checkbox', name='넥라인 보기', exact=True)
        neckline.click()
        body = ink_pixels(canvas)
        neck_pixels = both[1] - body[1]
        toggle.click()
        expect(key).to_have_count(0)
        neither = ink_pixels(canvas)
        body_pixels = body[0] - neither[0]
        assert min(body_pixels, neck_pixels) > 8, (pattern, day, body_pixels, neck_pixels)

        toggle.click()
        if choice.get_attribute('aria-pressed') != 'true':
            choice.click()
        before = item['body'][-1]['date']
        previous = days[days.index(before) - 1]
        if viewport:
            # 양쪽 선이 모두 보이던 일봉에서 직접 주봉으로 전환한다.
            neckline.click()
            expect(neckline).to_be_checked()
            page.get_by_role('radio', name='1W').click()
            expect(toggle).to_have_count(0)
            expect(key).to_have_count(0)
            expect(page.locator('canvas').first).to_be_visible()
            geometry.assert_no_candidate_ink(page.locator('canvas').first)
            page.get_by_role('radio', name='1D').click()
            expect(key).to_have_attribute('data-event-id', item['event_id'])
        page.get_by_role('radio', name='최근 3개월').click()
        canvas.scroll_into_view_if_needed()
        with page.expect_response(lambda r: r.url == api + previous, timeout=60000) as earlier:
            click_day(page, previous, days[-91:])
        assert earlier.value.ok
        earlier_items = earlier.value.json()['structure_overlays']
        expect(panel).to_have_attribute('data-date', previous)
        assert all(s['structure_id'] != item['structure_id'] for s in earlier_items)
        active = next((s for s in earlier_items if s['active']), None)
        if active:
            expect(key).to_have_attribute('data-event-id', active['event_id'])
        else:
            expect(key).to_have_count(0)
        if viewport:
            # 7월 12일의 활성 숏 관찰은 남아야 한다. 전날에 없던 롱 후보의 불투명 선색만 검사한다.
            assert active and active['direction'] == 'short' and active['stage'] == 'watch'
            geometry.assert_no_candidate_ink(canvas)
            print('탐지 전 날짜·주봉 전환 · 이전 후보 본체/넥라인 색 픽셀 각각 0개', flush=True)
        page.get_by_role('radio', name='1W').click()
        expect(toggle).to_have_count(0)
        expect(key).to_have_count(0)
        assert not errors, errors
        print(f"{fixture} · {pattern} · {day} · {item['stage']} · 본체 {body_pixels} / 넥라인 {neck_pixels}px", flush=True)
        return focus_bounds


def run(screenshot, viewport_only=False, *, frontend=None, baseline=False, contract_file=None):
    import pandas as pd
    from fastapi.staticfiles import StaticFiles
    from research.rise_response.browser.run_checks import ROOT, app
    from golden_support import load_daily_df
    from rounded_examples import frame_for

    app.mount('/', StaticFiles(directory=frontend or ROOT / 'frontend/dist', html=True))
    fixed = load_daily_df()
    contracts = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            print(f'Edge {browser.version} · 1366×768 / 1920×1080', flush=True)
            for pattern, day in [('double_bottom', '2022-07-21'), ('double_top', '2022-07-01'),
                                 ('triple_bottom', '2026-10-21'), ('triple_top', '2022-07-11')]:
                frame = fixed[fixed.open_time.dt.strftime('%Y-%m-%d') <= day]
                before = check_case(browser, frame, pattern, fixture='fixed', screenshot=screenshot,
                                    viewport=pattern == 'double_bottom', baseline=baseline, contracts=contracts)
                if pattern == 'double_bottom' and not baseline:
                    # 기존 고정 구조가 발생한 다음 날의 고가만 합성한다.
                    later = fixed[fixed.open_time.dt.strftime('%Y-%m-%d') <= '2022-07-22'].copy()
                    later.loc[later.index[-1], 'high'] *= 10
                    width, bounds = before
                    later_width, later_bounds = check_case(browser, later, pattern, fixture='fixed', historical_day=day)
                    # 큰 숫자의 가격축 라벨이 차지하는 폭은 라이브러리가 조절한다.
                    # 실제 가격 캔버스의 같은 너비로 x를 환산하고 y는 그대로 대조한다.
                    errors = [abs(a - (b * width / later_width if i < 2 else b))
                              for p, q in zip(bounds, later_bounds, strict=True)
                              for i, (a, b) in enumerate(zip(p, q, strict=True))]
                    assert max(errors) <= 2, ('미래 봉 전후 투영 경계 변화', before, later_width, later_bounds)
                    print(f'미래 봉 전후 실제 캔버스 너비 {width}/{later_width}px, '
                          f'동일 너비에서 두 곡선 x·y 경계 최대 차이 {max(errors):.1f}px', flush=True)
                if viewport_only:
                    return
            for pattern, bars in [('rounded_bottom', 19), ('rounded_top', 20)]:
                frame = frame_for(pattern).iloc[:bars].copy()
                frame['close_time'] = frame.open_time + pd.Timedelta(days=1, milliseconds=-1)
                check_case(browser, frame, pattern, fixture='synthetic', screenshot=screenshot,
                           baseline=baseline, contracts=contracts)
            if contract_file:
                if baseline:
                    contract_file.write_text(json.dumps(contracts, indent=2), encoding='utf-8')
                else:
                    assert contracts == json.loads(contract_file.read_text(encoding='utf-8')), '기존 API 필드 변경'
                    print('선택일 6개의 기존 통합 응답 SHA-256 일치', flush=True)
            if not baseline:
                check_case(browser, frame, pattern, fixture='synthetic', enabled=False)
                ended = frame_for('rounded_bottom').iloc[:21].copy()
                ended['close_time'] = ended.open_time + pd.Timedelta(days=1, milliseconds=-1)
                check_case(browser, ended, 'rounded_bottom', fixture='synthetic')
        finally:
            browser.close()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path, help='선택 사항. 고정·합성 차트 캡처를 저장할 폴더')
    parser.add_argument('--viewport-only', action='store_true', help='고정 시세 더블바텀의 좌표·전환만 검사')
    parser.add_argument('--baseline', action='store_true', help='같은 날짜의 수정 전 빌드 캡처')
    parser.add_argument('--frontend', type=Path, help='검사용 빌드 경로. 기본 frontend/dist')
    parser.add_argument('--contracts', type=Path, help='수정 전 응답 지문 저장 또는 수정 후 대조')
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ccx-overlay-screen-') as directory, patch.dict(os.environ, {
        'CCX_PERSONAL_DATA_DIR': directory, 'CCX_RAPID_DROP_SUPPORT_HISTORY': str(Path(directory) / 'history.jsonl'),
    }):
        run(args.screenshots, args.viewport_only, frontend=args.frontend, baseline=args.baseline, contract_file=args.contracts)
