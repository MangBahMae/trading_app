"""동결 캔들 평가기의 기간 어댑터. #19와 함께 있는 격리 연구 사본에서만 실측한다."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

DAY = timedelta(days=1)
VERSION = "candle-forward-window-v1"


def prepare_window(frame, start, end, as_of, *, context_bars=10, horizon=10):
    """워밍업, 발행 가능 기간, 결과 관찰용 후속 봉을 분리한다."""
    import pandas as pd

    if type(start) is not date or type(end) is not date or start > end:
        raise ValueError("평가 시작/종료 UTC 날짜 오류")
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("시간대가 있는 기준시각 필요")
    cutoff = as_of.astimezone(timezone.utc).date() - DAY
    last_needed = min(cutoff, end + horizon * DAY)
    if last_needed < start:
        raise ValueError("마감된 평가일 없음")
    opens = pd.to_datetime(frame.open_time, utc=True)
    if opens.isna().any():
        raise ValueError("누락된 일봉 시작 시각")
    selected = frame.loc[opens.dt.date <= last_needed].copy().reset_index(drop=True)
    selected["open_time"] = pd.to_datetime(selected.open_time, utc=True)
    selected["close_time"] = pd.to_datetime(selected.close_time, utc=True)
    times = selected.open_time
    if (selected.empty or not (times == times.dt.normalize()).all()
            or not (selected.close_time == times + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1)).all()):
        raise ValueError("마감 UTC 일봉 형식 오류")
    days = list(times.dt.date)
    if (days[0] > start - context_bars * DAY or days[-1] != last_needed
            or any(b != a + DAY for a, b in zip(days, days[1:]))):
        raise ValueError("워밍업 또는 마감 데이터 부족/중복/결측")
    effective_end = min(end, cutoff)
    first_index = days.index(start)
    end_index = days.index(effective_end)
    return selected, first_index, end_index


def _signature(sample, index):
    day = sample.bars[index].day
    return (tuple((s.direction, s.label, s.next_bar) for s in sample.signals if s.index == index),
            tuple((a.kind, a.label) for a in sample.annotations if a.day == day))


def evaluate_window(frame, start, end, as_of):
    """기존 #19 평가 함수 재사용. 신호 엔진에는 후속 관찰 봉을 주지 않는다."""
    from app.services import candle_validation as cv
    from app.services import candle_validation_trades as ct
    from app.services.signal_outcomes import DailyBar

    if cv.POLICY.horizons != (1, 3, 5, 10) or cv.CONTEXT_BARS != 10 or ct.MAX_BARS != 10:
        raise ValueError("동결된 v1 평가 계약 불일치")
    selected, first, last = prepare_window(frame, start, end, as_of)
    issuance_frame = selected.iloc[:last + 1].copy()
    sample = cv._adapt_frame(issuance_frame)
    # 모든 평가일에서 실제 그날까지만 입력한 발행 결과를 대조한다.
    for i in range(first, last + 1):
        prefix = cv._adapt_frame(issuance_frame.iloc[:i + 1].copy())
        if _signature(prefix, i) != _signature(sample, i):
            raise ValueError(f"과거 발행 불일치: {sample.bars[i].day}")
    bars = tuple(DailyBar(r.open_time.date(), r.open, r.high, r.low, r.close)
                 for r in selected.itertuples(index=False))
    if bars[:last + 1] != sample.bars:
        raise ValueError("발행/관찰 가격 불일치")
    by_index = defaultdict(list)
    for event in sample.signals:
        if first <= event.index <= last:
            by_index[event.index].append(event)
    signal_rows, controls, cases = defaultdict(list), defaultdict(list), []
    for i in range(first, last + 1):
        trend, volatility, growth = cv._context(bars, i)
        events = by_index[i]
        tasks = [(s.direction, s) for s in events] if events else [("long", None), ("short", None)]
        for direction, event in tasks:
            outcomes = cv._outcomes(bars, i, direction, as_of)
            target = signal_rows if event else controls
            for row in outcomes:
                target[direction, row["horizon"]].append(cv.Observation(bars[i].day, trend, volatility, growth, row))
            if event:
                cases.append(dict(day=bars[i].day.isoformat(), direction=direction, label=event.label,
                                  next_bar=event.next_bar, prior_trend=trend, volatility=volatility,
                                  path=[cv._bar_json(b) for b in bars[i:i + 11]], outcomes=outcomes))
    effective_end = bars[last].day
    summaries = [cv._summarize(signal_rows[d, h], controls[d, h], d, h, start, effective_end)
                 for d in ("long", "short") for h in cv.POLICY.horizons]
    trades = evaluate_trades(bars, by_index, first, last, ct)
    return dict(version=VERSION, evidence="window_research_unused_status_unverified",
                start=start.isoformat(), planned_end=end.isoformat(), observed_end=effective_end.isoformat(),
                as_of_utc=as_of.astimezone(timezone.utc).isoformat(),
                warmup_bars=first, evaluated_days=last-first+1, future_outcome_bars=len(bars)-last-1,
                unobserved_evaluation_days=(end-effective_end).days, prefix_checks=last-first+1,
                rows=summaries, cases=cases, trades=trades,
                annotations=[dict(day=a.day.isoformat(), kind=a.kind, label=a.label)
                             for a in sample.annotations if start <= a.day <= effective_end])


def evaluate_trades(bars, by_index, first, last, engine):
    """기간 시작 무포지션. 종료 뒤 신호는 제외하고 청산 관찰만 허용한다."""
    by_day = {b.day: b for b in bars}
    occupied = date.min
    rows = []
    for i in range(first, last + 1):
        day = bars[i].day
        directions = [s.direction for s in by_index.get(i, [])]
        if any(d not in ("long", "short") for d in directions) or len(set(directions)) != len(directions):
            raise ValueError("중복 또는 잘못된 방향의 발행")
        for direction in directions:
            row = dict(segment="window", signal_day=day.isoformat(), direction=direction,
                       entry_day=None, exit_day=None, reason=None, gross_return_pct=None, net_return_pct=None)
            if len(directions) > 1:
                row["status"] = "skipped_conflict"
            elif day < occupied:
                row["status"] = "skipped_overlap"
            else:
                occupied = engine._simulate(row, day, by_day, bars[-1].day)
            rows.append(row)
    return dict(method_version=engine.METHOD_VERSION, boundary_policy="flat_start_followup_exits_only",
                summary=engine._summary("window", bars[first:last + 1], rows), trades=rows)
