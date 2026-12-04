"""실제 가격 캔버스의 봉 꼬리와 오버레이 피벗을 독립적으로 읽는 Edge 검사."""
from playwright.sync_api import expect


def frames(page):
    page.mouse.move(0, 0)
    page.evaluate('() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))')


def candle_columns(canvas):
    # 구조를 끈 가격 패널에서 비선택 캔들의 두 색으로 실제 봉별 좌우 폭과 꼬리 끝을 읽는다.
    return canvas.evaluate("""c => {
      const {data} = c.getContext('2d').getImageData(0, 0, c.width, c.height);
      const bars = [];
      for (let x = 0; x < c.width; x++) {
        let high = c.height, low = -1;
        for (let y = 0; y < c.height; y++) {
          const i = 4 * (c.width*y+x), r=data[i], g=data[i+1], b=data[i+2];
          if (!((r===47 && g===130 && b===119) || (r===169 && g===80 && b===79))) continue;
          high = Math.min(high, y); low = y;
        }
        if (low < 0) continue;
        const prev = bars.at(-1);
        if (prev && prev.right === x-1) {
          prev.right=x; prev.high=Math.min(prev.high, high); prev.low=Math.max(prev.low, low);
        } else bars.push({left:x, right:x, high, low});
      }
      return bars;
    }""")


def matched_pivots(page, canvas, toggle, item, frame):
    toggle.click()
    expect(toggle).not_to_be_checked()
    frames(page)
    bars = candle_columns(canvas)
    bounds = canvas.bounding_box()
    legend = page.get_by_test_id('chart-legend-ohlc').locator('span').first
    result = []
    for index, point in enumerate(item['body']):
        which = 'high' if index == 1 else 'low'
        assert frame.loc[frame.open_time.dt.strftime('%Y-%m-%d') == point['date'], which].item() == point['price']
        low, high = 0, len(bars) - 1
        while low <= high:
            mid = (low + high) // 2
            bar = bars[mid]
            x = round((bar['left'] + bar['right']) / 2)
            page.mouse.move(bounds['x'] + x, bounds['y'] + bounds['height'] * .6)
            page.evaluate('() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))')
            date = legend.inner_text()
            if date == point['date']:
                result.append((x, bar[which]))
                break
            if date < point['date']:
                low = mid + 1
            else:
                high = mid - 1
        else:
            raise AssertionError(f"확대·이동 후 가격 차트에서 날짜를 찾지 못함: {point['date']}")
    toggle.click()
    expect(toggle).to_be_checked()
    frames(page)
    # 배경과 합성되지 않은 후보색을 실제 꼬리 중심의 2px 이내에서 확인한다.
    aligned = canvas.evaluate("""(c, points) => {
      const {data} = c.getContext('2d').getImageData(0, 0, c.width, c.height);
      return points.map(([x,y]) => {
        let error=Infinity;
        for (let dy=-2; dy<=2; dy++) for (let dx=-2; dx<=2; dx++) {
          const i = 4*((y+dy)*c.width+x+dx);
          if (data[i]===131 && data[i+1]===223 && data[i+2]===237) error=Math.min(error, Math.hypot(dx,dy));
        }
        return error;
      });
    }""", result)
    assert all(error <= 2 for error in aligned), (result, aligned)
    return result, max(aligned)


def check_viewport(page, canvas, toggle, item, frame):
    assert item['pattern'] == 'double_bottom' and item['stage'] == 'candidate'
    assert page.evaluate('devicePixelRatio') == 1
    start, e1 = matched_pivots(page, canvas, toggle, item, frame)
    bounds = canvas.bounding_box()
    x, y = bounds['x'] + bounds['width'] * .5, bounds['y'] + bounds['height'] * .55
    page.mouse.move(x, y)
    page.mouse.wheel(0, -100)
    zoom, e2 = matched_pivots(page, canvas, toggle, item, frame)
    assert zoom[-1][0] - zoom[0][0] > start[-1][0] - start[0][0] + 3, (start, zoom)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 50, y, steps=10)
    page.mouse.up()
    pan, e3 = matched_pivots(page, canvas, toggle, item, frame)
    assert min(b[0] - a[0] for a, b in zip(zoom, pan, strict=True)) > 10, (zoom, pan)
    page.set_viewport_size({'width': 1250, 'height': 850})
    expect(canvas).not_to_have_js_property('clientHeight', round(bounds['height']))
    resized, e4 = matched_pivots(page, canvas, toggle, item, frame)
    assert max(abs(b[1] - a[1]) for a, b in zip(pan, resized, strict=True)) > 5, (pan, resized)
    print(f'구간 확대·휠 확대·팬·창 크기 변경 · 실제 3봉 꼬리 대조 12회 · 최대 거리 {max(e1,e2,e3,e4):.1f}px',
          flush=True)


def assert_no_candidate_ink(canvas):
    frames(canvas.page)
    colors = canvas.evaluate("""c => {
      const {data} = c.getContext('2d').getImageData(0, 0, c.width, c.height);
      let body=0, neckline=0;
      for (let i=0; i<data.length; i+=4) {
        if (data[i]===131 && data[i+1]===223 && data[i+2]===237) body++;
        if (data[i]===220 && data[i+1]===227 && data[i+2]===236) neckline++;
      }
      return [body,neckline];
    }""")
    assert colors == [0, 0], colors
