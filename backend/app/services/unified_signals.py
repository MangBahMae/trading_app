"""UTC 마감 일봉의 기존 엔진 사건과 시장 근거를 조회한다. 원본 플래그와 도형 이력은 읽기 전용이다."""
from dataclasses import replace
from datetime import date
import logging
import sqlite3

import numpy as np
import pandas as pd
from requests import RequestException

from app.services import chart_structure, dashboard, rapid_drop_signals as drop, rapid_drop_support_history as journal
from app.services import daily_bullish_engulfing, engulfing_evidence, engulfing_support, structure_overlays
from app.services import rise_response, rounded_structure, triple_structure, unified_context, unified_decisions, unified_guidance
from data_fetcher import daily_ohlc

DATA_SOURCE = 'market'
logger = logging.getLogger(__name__)
HISTORY_ERROR = '당시 수동 도형 이력을 조회하지 못해 통합 판단을 보류합니다.'
PRICE_ERROR = '연속된 UTC 마감 일봉의 가격을 확인할 수 없어 통합 판단을 보류합니다.'


def _unavailable(day, reason):
    state = dict(date=str(day), market=None, context=None, signals=[], cautions=[], warnings=[reason] if reason else [],
                 decision=dict(stage='unknown', direction='neutral', label='미확인 · 통합 판단 보류', event_ids=[]))
    if dashboard.feature_flags.ENABLE_STRUCTURE_OVERLAYS:
        state['structure_overlays'] = []
    return state


def _history_status(day, available, recorded, since, partial):
    if not available or not recorded or (since and day < since):
        return 'unknown'
    return 'partial' if partial else 'recorded'


def _unavailable_row(frame, index, reason, now, history_status='unknown'):
    state = _unavailable(frame.open_time.iloc[index].date(), reason)
    if dashboard.feature_flags.ENABLE_DAILY_BULLISH_ENGULFING:
        pair = list(frame.iloc[max(0, index - 1):index + 1].itertuples(index=False))
        shape = daily_bullish_engulfing.detect(pair[0] if len(pair) == 2 else None, pair[-1], now=now)
        state['daily_bullish_engulfing'] = dict(shape=shape, reactions=[], manual_history=history_status,
            position_status='unavailable',
            classification='shape_only' if shape['status'] == 'detected' else None)
    return state


def _drop_inputs(frame, versions, cfg):
    levels = [drop.engine().Level(v['key'], v['bottom'], v['top'], date.fromisoformat(v['known_from']),
                                  date.fromisoformat(v['through']), v.get('support_id'))
              for v in versions if v['kind'] in ('horizontal', 'zone')]
    volume = chart_structure.normalized_volume(frame)
    observations = drop.daily_observations(frame.assign(volume=volume), levels, cfg, fill_missing_volume=volume.hasnans)
    if not volume.hasnans:
        return observations
    # 가격·수동 지지 후보는 거래량 없이도 성립한다. 누락된 분모로 만든 자동 거래량 기준은
    # 생성일과 이후 재시험 모두 제외하고, 원본 사건의 알 수 없는 거래량 배수도 표시하지 않는다.
    known = volume.notna().rolling(cfg.volume_bars + 1).sum().eq(cfg.volume_bars + 1)
    missing_days = set(frame.loc[volume.isna(), 'open_time'].dt.date)
    unsupported = set()
    cleaned = []
    for row, valid in zip(observations, known, strict=True):
        if not valid:
            unsupported.update(a.id for a in row.active_anchors if a.source == 'auto' and a.day == row.day)
        events = tuple(replace(e, volume_ratio_recent=e.volume_ratio_recent if valid else None,
                               volume_high_recent=bool(valid and e.volume_high_recent),
                               volume_ratio_anchor_red=None if row.day in missing_days or e.volume_red_anchor_day in missing_days
                               else e.volume_ratio_anchor_red) for e in row.events if e.anchor_id not in unsupported)
        cleaned.append(replace(row, events=events, active_anchors=tuple(a for a in row.active_anchors if a.id not in unsupported),
                               active_candidates=tuple(c for c in row.active_candidates if c.anchor_id not in unsupported)))
    return cleaned


def _valid_prefix(frame):
    """결측·시간 단절을 넘겨 패턴을 잇지 않는다. 오류 전 날짜의 판정은 그대로 보존한다."""
    # 이후 소수 가격의 봉이 추가돼도 과거 근거 문구·자료형이 달라지지 않게 한다.
    prices, valid = daily_ohlc(frame)
    times = frame.open_time
    valid &= times.notna() & times.eq(times.dt.normalize())
    if len(times) > 1:
        valid.iloc[1:] &= times.diff().iloc[1:].eq(pd.Timedelta(days=1))
    broken = np.flatnonzero(~valid)
    stop = int(broken[0]) if broken.size else len(frame)
    return frame.assign(**{c: prices[c] for c in prices}).iloc[:stop]


def _rows(frame, versions, history_available, *, last_only=False, recorded_from=None, drawings_recorded=True,
          partial_history=False, now=None):
    if frame.empty:
        return []
    frame = frame.reset_index(drop=True)
    prefix = _valid_prefix(frame)
    def history_on(day):
        return _history_status(day, history_available, drawings_recorded, recorded_from, partial_history)

    if last_only and len(prefix) < len(frame):
        return [_unavailable_row(frame, len(frame) - 1, PRICE_ERROR, now, history_on(str(frame.open_time.iloc[-1].date())))]
    versions = tuple(versions)
    cfg = drop.config()
    observations = _drop_inputs(prefix, versions, cfg)
    projected = drop.project_observations(observations, cfg, include_history=False)
    averages = unified_context.market_frame(prefix) if not prefix.empty else None
    candles = unified_context.candle_reactions(prefix, versions) if not prefix.empty else {}
    trackers = [triple_structure.TripleTracker(top=False), triple_structure.TripleTracker(top=True)]
    rounded_trackers = ([rounded_structure.RoundedTracker(top=side) for side in (False, True)]
                        if dashboard.feature_flags.ENABLE_ROUNDED_STRUCTURE else [])
    explain = dashboard.feature_flags.ENABLE_SIGNAL_CONTEXT_EXPLANATIONS
    if explain and not prefix.empty:
        candle_input = prefix.assign(volume=chart_structure.normalized_volume(prefix))
        for i, extra in dashboard.pipeline.daily_candle_signals(candle_input, require_known_volume=True).items():
            if extra:
                candles.setdefault(i, []).extend(extra)
    guidance_enabled = dashboard.feature_flags.ENABLE_DECISION_GUIDANCE
    overlays_enabled = dashboard.feature_flags.ENABLE_STRUCTURE_OVERLAYS
    engulfing_enabled = dashboard.feature_flags.ENABLE_DAILY_BULLISH_ENGULFING
    if engulfing_enabled and now is None:
        now = pd.Timestamp.now(tz='UTC')
    candidate_evidence = {}
    issued_drop_retests = set()
    bars, rows, retired, aliases = [], [], set(), {}
    rise_origins = {}
    for index, bar, rise, breakout, facts in chart_structure.iter_structure_inputs(prefix, versions, drop_observations=observations):
        day = rise['date']
        history_status = history_on(day)
        known = history_status != 'unknown'
        bars.append(bar)
        doubles, triples, rounds = [], [], []
        for side, tracker in enumerate(trackers):
            triple = tracker.advance(index, bars, rise, breakout, facts, history_available)
            double = tracker.double.rows[-1]['signal']
            doubles.append(double)
            if triple:
                triples.append(triple)
            if rounded_trackers:
                originals = tuple(item for item in (double, triple) if item)
                rounded = rounded_trackers[side].advance(index, bars, rise, breakout, facts, history_available,
                                                         originals=originals)
                if rounded:
                    rounds.append(rounded)
        drop_day = projected[day]
        drop_day['max_age'] = cfg.max_age
        describe_day = guidance_enabled and (not last_only or index == len(frame) - 1)
        if guidance_enabled:
            issued_drop_retests.update(e.anchor_id for e in observations[index].events
                                       if e.kind in ('auto_retest_long', 'manual_retest_long'))
        for event in rise['events']:
            if event['kind'] in rise_response.ISSUED:
                rise_origins[event['id']] = event
        result = unified_decisions.summarize(rise=rise, breakout=breakout, drop=drop_day, triples=triples, rounded=rounds,
                                             bottom=doubles[0], top=doubles[1],
                                             complete=history_available, retired_candidate_ids=retired, candidate_aliases=aliases,
                                             rise_origins=rise_origins, explain_lifetimes=explain,
                                             collect_guidance_sources=describe_day)
        original_decision, original_signals = result['decision'], result['signals']
        if engulfing_enabled:
            previous = bars[-2] if index else None
            shape = daily_bullish_engulfing.detect(previous, bar, now=now)
            reactions = []
            location_available = history_available
            if shape['status'] == 'detected' and history_available:
                try:
                    reactions = engulfing_support.reactions(day, bar, previous_bar=previous,
                        observation=observations[index], rise=rise, breakout=breakout,
                        structures=[s for s in (*doubles, *triples, *rounds) if s], versions=versions)
                except (KeyError, TypeError, ValueError, IndexError, ArithmeticError):
                    logger.exception('상승 장악형의 원본 지지 반응을 확인할 수 없습니다 (%s)', day)
                    location_available = False
            engulfing = engulfing_evidence.attach(result, shape, reactions, history_status, candidate_evidence)
            engulfing['position_status'] = 'evaluated' if location_available else 'unavailable'
        for state in rise['details']['lifecycle']:
            if state.get('ended_on'):
                rise_origins.pop(state['id'], None)
        guidance_sources = result.pop('guidance_sources', ())
        retired.update(result.pop('retired_candidate_ids'))
        aliases.update(result.pop('candidate_aliases'))
        single_bar_ids = result.pop('single_bar_ids', ())
        if last_only and index != len(frame) - 1:
            continue
        market, context, cautions = unified_context.describe(index, averages, bar, rise, facts, versions,
                                                             **result, drawings_known=known, breakout_events=breakout['events'],
                                                             extended=explain, candles=candles.get(index, ()))
        if original_decision != result['decision']:
            # 롱 관찰 때문에 대표 방향이 중립으로 바뀌어도 기존 숏·시장 위험을 보존한다.
            _, _, prior_cautions = unified_context.describe(index, averages, bar, rise, facts, versions,
                original_decision, original_signals, drawings_known=known, breakout_events=breakout['events'],
                extended=explain, candles=candles.get(index, ()))
            cautions = list(dict.fromkeys([*prior_cautions, *cautions]))
        for candle in candles.get(index, ()):
            location = ' · 당시 존 접촉' if candle.near_zone else ''
            market['evidence'].append(f'캔들 판정 · {candle.text}{location}')
        warnings = [] if history_available else [HISTORY_ERROR]
        if not known and history_available:
            warnings.append('당시 수동 도형 이력 미확인 · 가격과 확인된 사건만 표시합니다.')
        if result['decision']['stage'] == 'none' and facts['drop_phase'] == 'insufficient' and index == 0:
            result['decision'] = _unavailable(day, None)['decision']
            warnings.append('첫 마감봉으로 이전 가격 반응을 확인할 수 없습니다.')
        if explain:
            context['explanations'] = unified_context.explain(
                bars=bars, rise=rise, breakout=breakout, structures=[s for s in (*doubles, *triples, *rounds) if s],
                versions=versions, context=context, decision=result['decision'], signals=result['signals'],
                candles=candles.get(index, ()), volume_multiple=cfg.volume_multiple)
            context['explanations']['single_bar_ids'] = single_bar_ids
        elif facts['volume_ratio'] is not None:
            volume_label = '고거래량 확인' if facts['volume_ratio'] >= cfg.volume_multiple else '고거래량 기준 미충족'
            market['evidence'].append(f"직전 {cfg.volume_bars}봉 평균 대비 {facts['volume_ratio']:.2f}배 · {volume_label}")
        if describe_day or overlays_enabled:
            structures = dict(double_bottom=doubles[0], double_top=doubles[1])
            structures.update((s['pattern'], s) for s in (*triples, *rounds))
        if overlays_enabled:
            bottom_tracker = trackers[0].double
            previous_bottom = bottom_tracker.rows[-2]['signal'] if index else None
            result['structure_overlays'] = structure_overlays.build(
                result['decision'], result['signals'], structures, bars, bottom_tracker.indices, previous_bottom)
        if describe_day:
            result['guidance'] = unified_guidance.build(
                day, result['decision'], result['signals'], guidance_sources, structures=structures,
                rise=rise, origins=rise_origins, breakout=breakout, drop=drop_day, bar=bar, versions=versions,
                cfg=cfg, issued_drop_retests=issued_drop_retests)
        if engulfing_enabled:
            result['daily_bullish_engulfing'] = engulfing
        rows.append(dict(date=day, **result, market=market, context=context, cautions=cautions, warnings=warnings))
    rows.extend(_unavailable_row(frame, i, PRICE_ERROR, now, history_on(str(frame.open_time.iloc[i].date())))
                for i in range(len(prefix), len(frame)))
    return rows


def build_timeline(frame, versions=(), *, history_available=True):
    """검증용 마감봉 이력. 각 날짜 결과는 해당 날짜까지 알려진 자료만 포함한다."""
    return _rows(frame, versions, history_available)


def response_for_date(day: date, now=None):
    enabled = dashboard.feature_flags.ENABLE_UNIFIED_SIGNALS
    envelope = dict(enabled=enabled, symbol='BTCUSDT', interval='1d', data_source=DATA_SOURCE)
    if not enabled:
        return {**envelope, **_unavailable(day, None)}
    try:
        frame = drop.closed_daily_through(day, now)
    except (ValueError, KeyError, OSError, RuntimeError, RequestException, sqlite3.Error):
        return {**envelope, **_unavailable(day, PRICE_ERROR)}
    try:
        history = journal.load_drawing_versions(as_of=day)
    except (OSError, ValueError, sqlite3.Error):
        state = _unavailable_row(frame, len(frame) - 1, HISTORY_ERROR, now) if not frame.empty else _unavailable(day, HISTORY_ERROR)
        return {**envelope, **state}
    try:
        recorded = history.get('recording_started_at')
        state, = _rows(frame, history['versions'], True, last_only=True, recorded_from=recorded[:10] if recorded else None,
                       drawings_recorded=history['status'] == 'recorded',
                       partial_history=bool(history.get('unsupported_line_ids')), now=now)
        if history.get('unsupported_line_ids'):
            state['warnings'].append('당시 좌표를 확인할 수 없는 수동 도형은 근거에서 제외했습니다.')
    except (ValueError, ArithmeticError, KeyError, TypeError, IndexError, RuntimeError, OSError, sqlite3.Error):
        logger.exception('통합 신호 원본 조회 실패 (%s)', day)
        state = _unavailable(day, '원본 신호를 조회하지 못해 통합 판단을 보류합니다.')
    return {**envelope, **state}
