"""가격 곡선의 17봉 창마다 문서 규칙을 독립 계산하고 실제 둥근 상태기의 결과와 대조한다."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
import json
from math import isclose
from pathlib import Path
import sys


PATTERNS = ('rounded_bottom', 'rounded_top')
# 기준 58710b8의 문서값을 사용한다. 엔진 상수를 가져오면 독립 감사에서 기준 변경을 발견할 수 없다.
SIZE = 17
LIMITS = {'watch': 12, 'confirmed': 8, 'candidate': 8}
GEOMETRY = ('trend_move', 'slowing_range', 'flat_spread', 'flat_extreme', 'turn_move',
            'trend_steps', 'trend_concentration', 'slowing_steps', 'slowing_concentration',
            'turn_steps', 'turn_concentration')
ORDER = ('idle', 'fresh_window', *GEOMETRY, 'distinct_from_retries', 'boundary_held')


def _inclusive(value, floor):
    return value >= floor or isclose(value, floor, rel_tol=1e-12)


def _measure(window, top):
    close = [float(b.close) for b in window]
    blocks = [close[i:i+5] for i in (0, 4, 8, 12)]
    # 분모가 서로 다른 구간의 변화율끼리 비교한다. 한 봉 쏠림의 분모는 절대가격 순이동이다.
    rates = [100 * (g[-1] - g[0]) / g[0] for g in blocks]
    direction = 1 if top else -1
    first, slower, turn = direction * rates[0], direction * rates[1], -direction * rates[3]
    spread = 100 * (max(blocks[2]) - min(blocks[2])) / min(blocks[2])
    extreme = max if top else min
    shared_extreme = extreme(blocks[2]) == extreme(close)
    checks = dict(trend_move=_inclusive(first, 3.),
                  slowing_range=first > 0 and _inclusive(slower, .1 * first) and _inclusive(.7 * first, slower),
                  flat_spread=_inclusive(1., spread), flat_extreme=shared_extreme, turn_move=_inclusive(turn, 2.))
    moves = {}
    for name, g, sign in [('trend', blocks[0], direction), ('slowing', blocks[1], direction), ('turn', blocks[3], -direction)]:
        changes = [after - before for before, after in zip(g, g[1:])]
        net = sign * (g[-1] - g[0])
        count = sum(sign * change > 0 for change in changes)
        largest = max(map(abs, changes))
        moves[name] = dict(aligned_days=count, max_step_share=largest / net if net > 0 else None)
        checks[name + '_steps'] = count >= 3
        checks[name + '_concentration'] = net > 0 and _inclusive(.60 * net, largest)
    boundary = float(window[0].low if top else window[0].high)
    boundary_held = min(close[1:]) >= boundary if top else max(close[1:]) <= boundary
    metrics = dict(phase_change_pct=dict(zip(('trend', 'slowing', 'flat', 'turn'), rates, strict=True)),
                   slowing_ratio=slower / first if first > 0 else None, flat_spread_pct=spread,
                   flat_close_extreme=extreme(blocks[2]), window_close_extreme=extreme(close),
                   directional_steps=moves, boundary=boundary,
                   extreme_price=float(extreme((b.high if top else b.low) for b in window)))
    return checks, metrics, boundary_held


def _overlap(tests, days, window, top):
    wick = [b.high if top else b.low for b in window[8:13]]
    lower, upper = min(wick), max(wick)
    return [points for points in tests if all(days[0] <= p['date'] <= days[-1] for p in points)
            and any(days[8] <= p['date'] <= days[12] for p in points)
            and all(lower <= p['price'] <= upper for p in points)]


@dataclass
class _Life:
    stage: str
    issued: int
    boundary: float
    extreme: float
    detected: str
    breakout: str | None = None
    touch: str | None = None

    def step(self, index, today, yesterday, day, top):
        c, b = today.close, self.boundary
        if index - self.issued > LIMITS[self.stage]:
            return 'expired'
        if self.stage == 'watch':
            if (c > self.extreme if top else c < self.extreme):
                return 'broken'
            if (yesterday.close >= b > c if top else yesterday.close <= b < c):
                self.breakout = day
                return 'confirmed'
        elif (c >= b if top else c < b):
            return 'false_break' if self.stage == 'confirmed' else 'invalidated'
        elif self.stage == 'confirmed':
            if not top and today.low <= b <= today.high and c >= b:
                self.touch = day
                return 'candidate'
            if top:
                if self.touch is None and yesterday.close < b and today.open <= b <= today.high:
                    self.touch = day
                if self.touch and c < min(b, yesterday.close):
                    return 'candidate'
        return None


class _Direction:
    def __init__(self, top, engine, triples):
        self.top = top
        self.tracker = engine.RoundedTracker(top)
        self.original = triples.TripleTracker(top)
        self.tests = []
        self.life = None
        self.eligible_from = 0
        self.windows = []
        self.actual, self.expected = [], []
        self.lifecycle = Counter()
        self.mismatches = []

    def compare(self, day, field, expected, actual):
        if expected != actual:
            self.mismatches.append(dict(date=day, field=field, expected=expected, actual=actual))

    def observe(self, index, bars, days, market, breakout, context, engine):
        day = days[-1]
        top = self.top
        triple = self.original.advance(index, bars, market, breakout, context, True)
        originals = [self.original.double.rows[-1]['signal'], triple]
        for item in originals:
            if item and item['status'] == 'new' and item['kind'] in ('watch', 'low_retry', 'high_retry'):
                key = 'high' if top else 'low'
                points = item.get('tests') or [item['first_' + key], item['retry_' + key]]
                self.tests.append([{k: p[k] for k in ('date', 'price')} for p in points])
        raw = self.tracker.advance(index, bars, market, breakout, context, True, originals)
        start = index - SIZE + 1
        if start < 0:
            self.compare(day, 'short_history', None, raw and raw['kind'])
            return
        window, dates = bars[start:index+1], days[start:index+1]
        self.tests = [p for p in self.tests if p[0]['date'] >= dates[0]]
        geometry, metrics, boundary_ok = _measure(window, top)
        overlaps = _overlap(self.tests, dates, window, top)
        checks = dict(idle=self.life is None, fresh_window=start >= self.eligible_from, **geometry,
                      distinct_from_retries=not overlaps, boundary_held=boundary_ok)
        failed = [key for key in ORDER if not checks[key]]
        self.compare(day, 'geometry', all(geometry.values()), engine._phases(window, top) is not None)
        phase_dates = [dict(start_on=dates[i], end_on=dates[i+4]) for i in (0, 4, 8, 12)]
        self.compare(day, 'overlap', bool(overlaps), self.tracker.shares_flat_tests(window, phase_dates))
        new_stage = None
        if self.life:
            new_stage = self.life.step(index, bars[index], bars[index-1], day, top)
        elif not failed:
            new_stage = 'watch'
            self.life = _Life('watch', index, metrics['boundary'], metrics['extreme_price'], day)
            self.expected.append(day)
        expected_state = None
        if self.life:
            life = self.life
            if new_stage:
                life.issued, life.stage = index, new_stage
            ended = life.stage not in LIMITS
            expected_state = dict(kind=life.stage, status='ended' if ended else 'new' if new_stage else 'maintained',
                                  detected_on=life.detected, occurred_on=days[life.issued],
                                  breakout_on=life.breakout, retest_on=life.touch)
            if ended:
                self.life, self.eligible_from = None, index + 1
        actual_state = {k: raw[k] for k in ('kind', 'status', 'detected_on', 'occurred_on', 'breakout_on', 'retest_on')} if raw else None
        self.compare(day, 'tracking', expected_state, actual_state)
        if raw:
            self.lifecycle[raw['kind'] + '/' + raw['status']] += 1
            if raw['kind'] == 'watch' and raw['status'] == 'new':
                self.actual.append(day)
        self.windows.append(dict(start=dates[0], end=day, checks=checks, failed=failed, metrics=metrics,
                                 overlapping_tests=overlaps, expected=expected_state, actual=actual_state, index=index))

    def summarize(self, bars):
        remaining = self.windows
        funnel, fails = [], {}
        for key in ORDER:
            passed = [w for w in remaining if w['checks'][key]]
            funnel.append(dict(stage=key, entered=len(remaining), passed=len(passed), rejected=len(remaining)-len(passed)))
            fails[key] = sum(not w['checks'][key] for w in self.windows)
            remaining = passed
        missed = sorted((w for w in self.windows if w['failed']), key=lambda w: (
            len(w['failed']), -ORDER.index(w['failed'][0]), w['end']))
        closest = []
        for w in missed:
            if all(abs(w['index'] - previous['index']) >= SIZE for previous in closest):
                closest.append(w)
                if len(closest) == 5:
                    break
        last_gate = next((s['stage'] for s in funnel if s['entered'] and not s['passed']), None)
        return dict(funnel=funnel, reached_zero_at=last_gate, failed_independently=fails, watch_dates=self.expected,
                    actual_watch_dates=self.actual, lifecycle=dict(self.lifecycle),
                    nearest=[_details(w, bars) for w in closest])


def _details(record, bars):
    index = record['index']
    ohlc = [dict(date=b.open_time.date().isoformat(), **{k: float(getattr(b, k)) for k in ('open', 'high', 'low', 'close')})
            for b in bars[index+1-SIZE:index+1]]
    return {**{k: v for k, v in record.items() if k != 'index'}, 'ohlc': ohlc}


def _scan(frame):
    backend = str(Path(__file__).resolve().parents[2] / 'backend')
    if backend not in sys.path:
        sys.path.insert(0, backend)
    from app.services import chart_structure, rounded_structure, triple_structure
    trackers = {p: _Direction(p == 'rounded_top', rounded_structure, triple_structure) for p in PATTERNS}
    bars, days = [], []
    for i, bar, market, breakout, context in chart_structure.iter_structure_inputs(frame.reset_index(drop=True), ()):
        bars.append(bar)
        days.append(market['date'])
        for t in trackers.values():
            t.observe(i, bars, days, market, breakout, context, rounded_structure)
    return bars, trackers


def audit(frame):
    """양방향 모든 17봉 창과 실제 상태기를 검사한다. 반환값에는 가격·날짜와 집계만 포함한다."""
    bars, trackers = _scan(frame)
    mismatches = [dict(pattern=p, **m) for p, t in trackers.items() for m in t.mismatches]
    return dict(bars=len(bars), short_history_per_direction=min(len(bars), SIZE-1),
                full_windows_per_direction=max(0, len(bars)-SIZE+1),
                directions={p: t.summarize(bars) for p, t in trackers.items()},
                mismatch_count=len(mismatches), mismatches=mismatches,
                verdict='불일치' if mismatches else '계산 일치' if len(bars) >= SIZE else '17봉 미충족')


def inspect_window(frame, end_date, pattern):
    """선택 마감일까지의 접두만 받아 해당 17봉의 모든 검사와 실제 추적 결과를 재현한다."""
    if pattern not in PATTERNS:
        raise ValueError(f'방향은 {PATTERNS} 중 하나여야 합니다.')
    day = str(end_date)
    dates = frame.open_time.dt.strftime('%Y-%m-%d')
    if day not in set(dates):
        raise ValueError('선택일 마감봉이 없습니다.')
    selected = frame.loc[dates <= day]
    if len(selected) < SIZE:
        raise ValueError(f'선택일까지 {len(selected)}봉으로 17봉에 미달합니다.')
    bars, trackers = _scan(selected)
    current = trackers[pattern].windows[-1]
    return dict(pattern=pattern, **_details(current, bars))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=('fixed', 'latest'), default='fixed')
    parser.add_argument('--date', help='17번째 마감일 YYYY-MM-DD')
    parser.add_argument('--pattern', choices=PATTERNS)
    args = parser.parse_args()
    if bool(args.date) != bool(args.pattern):
        parser.error('--date와 --pattern을 함께 지정하세요.')
    from research.mvp_stabilization.live_check import load_prices, validate
    frame, stats = load_prices(args.source)
    validate(stats, latest=args.source == 'latest')
    report = inspect_window(frame, args.date, args.pattern) if args.date else audit(frame)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    if report.get('mismatch_count'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
