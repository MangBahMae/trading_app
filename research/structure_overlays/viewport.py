"""고정 시세의 봉·교차선과 실제 캔버스에 칠한 주석을 대조한다."""
from statistics import mean, median
from playwright.sync_api import expect


def frames(page):
    page.mouse.move(0, 0)
    page.evaluate('() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))')


def pane_geometry(canvas):
    # 캔들 몸통·꼬리, 빨간 주석 픽셀의 열별 위아래 경계를 따로 채집한다.
    return canvas.evaluate("""c => {
      const {data} = c.getContext('2d').getImageData(0, 0, c.width, c.height);
      const bars = [], ink = [];
      for (let x=0; x<c.width; x++) {
        let high=c.height, low=-1;
        let inkTop=c.height, inkBottom=-1;
        for (let y=0; y<c.height; y++) {
          const i=4*(y*c.width+x), r=data[i], g=data[i+1], b=data[i+2];
          if ((r===47 && g===130 && b===119) || (r===169 && g===80 && b===79)) {
            high=Math.min(high,y); low=y;
          }
          const alpha=(r-19)/(255-19);
          if (alpha>.25 && Math.abs(g-(23+alpha*(101-23)))<=2 &&
                            Math.abs(b-(34+alpha*(108-34)))<=2) {
            inkTop=Math.min(inkTop,y); inkBottom=y;
          }
        }
        if (inkBottom>=0) ink.push([x,inkTop,inkBottom]);
        if (low<0) continue;
        const prev=bars.at(-1);
        if (prev && prev.right===x-1) {
          prev.right=x; prev.high=Math.min(prev.high,high); prev.low=Math.max(prev.low,low);
        } else bars.push({left:x,right:x,high,low});
      }
      return {bars,ink,width:c.width,height:c.height};
    }""")


def linear_axis(pairs):
    # 날짜 축과 가격 축은 렌더러와 별개로 실제 봉의 x·y 픽셀에서 복원한다.
    xs, ys = zip(*pairs, strict=True)
    mx, my = mean(xs), mean(ys)
    slope = sum((x-mx)*(y-my) for x,y in pairs) / sum((x-mx)**2 for x in xs)
    return lambda x: my + slope*(x-mx)


def focused_curve_bounds(page, canvas):
    """두 실선의 가로·세로 경계를 실제 칠해진 픽셀로 읽는다."""
    frames(page)
    groups = []
    geom = pane_geometry(canvas)
    for column in geom['ink']:
        if not groups or column[0] - groups[-1][-1][0] > 5:
            groups.append([])
        groups[-1].append(column)
    assert len(groups) == 2, '확대한 더블바텀의 두 곡선이 분리되어야 함'
    bounds = [(group[0][0], group[-1][0], min(c[1] for c in group), max(c[2] for c in group))
              for group in groups]
    return geom['width'], bounds


def check_curves(page, canvas, toggle, item, frame):
    expect(toggle).to_be_checked()
    frames(page)
    geom = pane_geometry(canvas)
    bounds = canvas.bounding_box()
    # 특히 좁은 합성 봉에서는 재시험 마커가 꼬리를 가릴 수 있다. 같은 축에서 주석을
    # 잠시 숨긴 봉으로 좌표를 검산하고, 선택된 사건을 다시 표시한다.
    toggle.uncheck()
    frames(page)
    plain = pane_geometry(canvas)
    toggle.check()
    frames(page)
    assert (plain['width'], plain['height']) == (geom['width'], geom['height'])
    expect(page.get_by_role('group', name='차트 구조')).to_have_attribute('data-event-id', item['event_id'])
    dates = list(frame.open_time.dt.strftime('%Y-%m-%d'))
    prices = frame.set_index(frame.open_time.dt.strftime('%Y-%m-%d'))
    dates_px, prices_px, body_bounds = [], [], []
    bars = plain['bars']
    legend = page.get_by_test_id('chart-legend-ohlc').locator('span').first
    # 프로그램 내부 차트 API를 쓰지 않고 실제 교차선 날짜와 봉의 꼬리를 읽는다.
    for bar in bars:
        if bar['left'] <= 1 or bar['right'] >= geom['width']-2 or bar['low'] == bar['high']:
            continue
        x = (bar['left']+bar['right'])/2
        page.mouse.move(bounds['x']+x, bounds['y']+bounds['height']*.6)
        page.evaluate('() => new Promise(ok => requestAnimationFrame(ok))')
        day = legend.inner_text()
        if day not in dates or day == dates[-1]:
            continue
        row = prices.loc[day]
        dates_px.append((dates.index(day),x))
        prices_px.extend([(row.low,bar['low']), (row.high,bar['high'])])
        body_bounds.append((bar['left'], bar['right'], min(row.open,row.close), max(row.open,row.close)))
    assert len(dates_px) >= 3, dates_px
    px_date, px_price = linear_axis(dates_px), linear_axis(prices_px)
    last_x = px_date(len(dates)-1)
    half_body = median(right-left for left,right,*_ in body_bounds)/2
    last = prices.iloc[-1]
    body_bounds.append((last_x-half_body, last_x+half_body, min(last.open,last.close), max(last.open,last.close)))
    assert max(abs(px_date(i)-x) for i,x in dates_px)<2, dates_px
    # 넥라인 또는 확인 기호가 가린 꼬리의 끝에는 그 선 굵기만큼 차이가 날 수 있다.
    residuals = [abs(px_price(p)-y) for p,y in prices_px]
    assert sum(error < 2 for error in residuals) >= .9*len(residuals) and max(residuals)<5, residuals
    frames(page)
    columns = geom['ink']
    assert columns
    groups = []
    for column in columns:
        if not groups or column[0]-groups[-1][-1][0] > 5:
            groups.append([])
        groups[-1].append(column)

    curves = item['annotation_curves']
    count = 1 if item['pattern'].startswith('rounded_') else 3 if item['pattern'].startswith('triple_') else 2
    assert len(groups) == len(curves) == count, (item['pattern'], [(g[0][0],g[-1][0]) for g in groups])
    bottom = item['direction']=='long'
    side = 'low' if bottom else 'high'
    direction = 1 if bottom else -1
    centers, gaps = [], []
    legend_bounds = page.get_by_test_id('chart-legend-ohlc').locator('..').bounding_box()
    for curve, group in zip(curves, groups, strict=True):
        sample = curve['samples']
        for p in sample:
            assert prices.loc[p['date'], side] == p['price']
        centers_px = [px_date(dates.index(p['date'])) for p in sample]
        assert abs(centers_px[0]-group[0][0])<=6 and abs(centers_px[-1]-group[-1][0])<=6, (
            item['pattern'], centers_px, group[0], group[-1])
        centers.append(centers_px[len(centers_px)//2])
        # 분리된 각 호의 끝점 사이에는 극점 하나만 있다. 점선의 끊김과 픽셀 반올림을 허용한다.
        height = [direction * (top+low)/2 for _,top,low in group]
        center = height.index(max(height))
        assert height[center]-max(height[0],height[-1]) > 1, (item['pattern'],'왕복 없는 선분')
        for wing in (height[:center+1], height[:center:-1]):
            peak = wing[0]
            for y in wing:
                assert y >= peak-3, (item['pattern'],'추가 굴곡',peak,y)
                peak = max(peak,y)
        # 모든 기간에서 선의 중심은 각 봉의 바깥쪽에 있으며, 실제 극점에 둔 여백은 제한된다.
        deepest = (min if bottom else max)(sample, key=lambda p:p['price'])
        for p,x in zip(sample, centers_px, strict=True):
            col = min(group, key=lambda col:abs(col[0]-x))
            y = (col[1]+col[2])/2
            gap = direction*(y-px_price(p['price']))
            assert gap >= 2, (item['pattern'],p,gap)
            if p is deepest:
                gaps.append(gap)
                assert 3 <= gap <= 13, (item['pattern'],p,gap)
        for x,top,low in group:
            for left,right,body_low,body_high in body_bounds:
                if left < x < right:
                    edge = px_price(body_low if bottom else body_high)
                    assert (top >= edge-1 if bottom else low <= edge+1), (
                        item['pattern'],'몸통과 곡선 겹침', x,top,low,edge)
            if legend_bounds['x'] <= bounds['x']+x <= legend_bounds['x']+legend_bounds['width']:
                assert bounds['y']+top > legend_bounds['y']+legend_bounds['height'] or (
                    bounds['y']+low < legend_bounds['y']), (item['pattern'],'상단 범례 겹침')
            assert low < geom['height']*.59, (item['pattern'],'거래량 영역 겹침', low)
    return centers, gaps, px_price(prices.loc[curves[0]['pivot_date'],side]), bounds


def check_viewport(page, canvas, toggle, item, frame):
    assert item['pattern'] == 'double_bottom' and item['stage'] == 'candidate'
    assert page.evaluate('devicePixelRatio') == 1
    start, gaps, _, bounds = check_curves(page, canvas, toggle, item, frame)
    x, y = bounds['x'] + bounds['width'] * .5, bounds['y'] + bounds['height'] * .4
    page.mouse.move(x,y)
    page.mouse.wheel(0,-100)
    zoom, more, _, _ = check_curves(page, canvas, toggle, item, frame)
    gaps.extend(more)
    assert zoom[-1]-zoom[0] > start[-1]-start[0]+3
    page.mouse.move(x,y)
    page.mouse.wheel(0,100)
    unzoom, more, _, _ = check_curves(page, canvas, toggle, item, frame)
    gaps.extend(more)
    assert unzoom[-1]-unzoom[0] < zoom[-1]-zoom[0]-3
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+45,y,steps=10)
    page.mouse.up()
    pan, more, before_price, bounds = check_curves(page, canvas, toggle, item, frame)
    gaps.extend(more)
    assert min(b-a for a,b in zip(unzoom,pan,strict=True))>10
    axis_x = bounds['x']+bounds['width']+18
    page.mouse.move(axis_x,y)
    page.mouse.down()
    page.mouse.move(axis_x,y+45,steps=10)
    page.mouse.up()
    _, more, after_price, _ = check_curves(page, canvas, toggle, item, frame)
    gaps.extend(more)
    assert abs(after_price-before_price)>2, ('가격축이 그대로임', before_price,after_price)
    page.set_viewport_size({'width':1250,'height':850})
    expect(canvas).not_to_have_js_property('clientHeight', round(bounds['height']))
    _, more, _, _ = check_curves(page, canvas, toggle, item, frame)
    gaps.extend(more)
    print(f'구간 확대·휠 확대/축소·이동·가격축·창 크기 변경 · 극점 여백 {min(gaps):.1f}~{max(gaps):.1f}px',flush=True)


def check_manual_refocus(page, canvas, toggle, screenshot):
    """가격축을 눌러 축소한 화면은 유지하되, 사용자가 구간 확대를 다시 누르면 복원한다."""
    focus = page.get_by_role('button', name='구간 확대', exact=True)
    original_viewport = page.viewport_size
    page.set_viewport_size({'width': 1100, 'height': 650})
    focus.click()

    def height_in_pixels():
        frames(page)
        geom = pane_geometry(canvas)
        return (max(b['low'] for b in geom['bars']) - min(b['high'] for b in geom['bars']),
                max(col[2] for col in geom['ink']) - min(col[1] for col in geom['ink']))

    initial = height_in_pixels()
    bounds = canvas.bounding_box()
    axis_x = bounds['x'] + bounds['width'] + 18
    page.mouse.move(axis_x, bounds['y'] + bounds['height'] * .20)
    page.mouse.down()
    page.mouse.move(axis_x, bounds['y'] + bounds['height'] * .84, steps=12)
    page.mouse.up()
    compressed = height_in_pixels()
    assert all(small < .65 * normal for small, normal in zip(compressed, initial, strict=True)), (
        '가격축 드래그 후 봉·곡선 압축', initial, compressed)
    toggle.uncheck()
    toggle.check()
    preserved = height_in_pixels()
    assert all(abs(a-b) <= 2 for a, b in zip(compressed, preserved, strict=True)), (
        '표시 토글이 수동 가격축을 바꿈', compressed, preserved)
    focus.click()
    restored = height_in_pixels()
    if screenshot:
        folder = screenshot / 'focus'
        folder.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(folder / 'double-bottom-refocus-1100x650.png'))
    assert all(abs(a-b) <= 3 for a, b in zip(initial, restored, strict=True)), (
        '구간 확대 후 봉·곡선 높이가 복원되지 않음', initial, compressed, restored)
    print(f'1100×650 가격축 수동 축소·표시 토글·명시적 재확대 (봉/곡선 px) '
          f'{initial} → {compressed} → {preserved} → {restored}', flush=True)
    page.set_viewport_size(original_viewport)
    focus.click()


def assert_no_candidate_ink(canvas):
    frames(canvas.page)
    counts = canvas.evaluate("""c => {
      const {data}=c.getContext('2d').getImageData(0,0,c.width,c.height);
      let body=0,neckline=0;
      for (let i=0;i<data.length;i+=4) {
        if (data[i]===255 && data[i+1]===101 && data[i+2]===108) body++;
        if (data[i]===220 && data[i+1]===227 && data[i+2]===236) neckline++;
      }
      return [body,neckline];
    }""")
    assert counts == [0, 0], counts
