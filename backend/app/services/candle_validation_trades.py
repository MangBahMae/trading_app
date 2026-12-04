"""고정 BTC 일봉의 모의매매 규약 v1. 결과 집계에 앞서 정한 단일 시나리오.

신호 마감 다음 UTC 일봉 시가에 1단위를 진입한다. 그 시가를 기준으로
손절 2%, 익절 4%, 진입봉 포함 10봉째 종가 청산이다. 이후 시가가 장벽을
넘으면 시가를 먼저 적용한다. 시가가 장벽 사이이고 한 봉에서 양쪽 장벽에
닿으면 손절 우선이다. 양방향 모두 매수는 +0.05%, 매도는 -0.05% 슬리피지,
수수료는 실제 진입·청산 명목 각각 0.05%. 수익률 분모는 1단위의 진입 시가.
펀딩·레버리지·청산·복리는 모델링하지 않는다.

앞 70%(봉 수 내림)와 뒤 30%의 경계는 시세 기간만으로 고정한다. 앞 구간에서
최대 보유 기간이 뒤 구간을 침범할 신호는 실제 조기 청산 여부를 보기 전에
제외한다. 두 구간은 각각 무포지션으로 시작한다. 같은 날 양방향 신호는 모두
건너뛰고 양방향 통틀어 다음 시가에는 한 포지션만 보유한다. 청산일 마감 신호는
그 다음날부터 다시 진입할 수 있다. 결측으로 청산일을 알 수 없으면 겹치는
신호를 최대 만기까지 보수적으로 막는다. 확정 청산 거래만 성과 분모에 들어간다.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import fmean
from typing import Iterable, Sequence

from app.services.signal_outcomes import DailyBar

METHOD_VERSION = "fixed-daily-trades-v1"
STOP_PCT = 2.0
TARGET_PCT = 4.0
MAX_BARS = 10
FEE_PCT_PER_SIDE = 0.05
SLIPPAGE_PCT_PER_SIDE = 0.05
EARLY_PCT = 70
DAY = timedelta(days=1)


def _exit_quote(bar: DailyBar, sign: int, stop: float, target: float):
    """시가 체결 순서를 우선하고, 일중 순서를 알 수 없는 경우 보수적으로 처리."""
    if sign * (bar.open - stop) <= 0:
        return bar.open, "stop_gap"
    if sign * (bar.open - target) >= 0:
        return bar.open, "target_gap"
    adverse, favorable = (bar.low, bar.high) if sign == 1 else (bar.high, bar.low)
    hit_stop = sign * (adverse - stop) <= 0
    hit_target = sign * (favorable - target) >= 0
    if hit_stop:
        return stop, "both_stop_first" if hit_target else "stop_loss"
    if hit_target:
        return target, "take_profit"
    return None


def _simulate(row: dict, day: date, by_day: dict[date, DailyBar], last: date) -> date:
    """행에 산출 근거를 채우고, 다음 진입을 막는 마지막 보유일을 반환한다."""
    sign = 1 if row["direction"] == "long" else -1
    maturity = day + MAX_BARS * DAY
    fee = FEE_PCT_PER_SIDE / 100
    slip = SLIPPAGE_PCT_PER_SIDE / 100
    for offset in range(1, MAX_BARS + 1):
        current = day + offset * DAY
        bar = by_day.get(current)
        if bar is None:
            row["status"] = "pending" if current > last else "missing_data"
            return maturity
        if offset == 1:
            entry = bar.open
            entry_fill = entry * (1 + sign * slip)
            stop = entry * (1 - sign * STOP_PCT / 100)
            target = entry * (1 + sign * TARGET_PCT / 100)
            row.update(entry_day=current.isoformat(), entry_open=entry, entry_fill=entry_fill)

        quote = _exit_quote(bar, sign, stop, target)
        if quote is None:
            if offset < MAX_BARS:
                continue
            quote = bar.close, "time_limit"
        exit_price, reason = quote
        exit_fill = exit_price * (1 - sign * slip)
        fees = (entry_fill + exit_fill) * fee
        row.update(
            status="closed", reason=reason, exit_day=current.isoformat(), bars_held=offset,
            exit_quote=exit_price, exit_fill=exit_fill,
            gross_return_pct=100 * sign * (exit_price - entry) / entry,
            net_return_pct=100 * (sign * (exit_fill - entry_fill) - fees) / entry,
        )
        return current
    raise AssertionError("최대 보유 기간 안에 평가를 종료해야 합니다")


def _performance(rows: list[dict]) -> dict:
    closed = [r for r in rows if r["status"] == "closed"]
    net = [r["net_return_pct"] for r in closed]
    n = len(net)
    wins = sum(value > 0 for value in net)
    return {
        "closed": n, "wins": wins, "losses": sum(value < 0 for value in net),
        "breakeven": sum(value == 0 for value in net),
        "net_win_rate_pct": wins * 100 / n if n else None,
        "mean_gross_return_pct": fmean(r["gross_return_pct"] for r in closed) if n else None,
        "mean_net_return_pct": fmean(net) if n else None,
    }


def _summary(name: str, bars: Sequence[DailyBar], rows: list[dict]) -> dict:
    counts = Counter(r["status"] for r in rows)
    return {
        "id": name, "start_day": bars[0].day.isoformat() if bars else None,
        "end_day": bars[-1].day.isoformat() if bars else None,
        "signals": len(rows), **_performance(rows),
        **{key: counts[key] for key in (
            "skipped_overlap", "skipped_conflict", "excluded_boundary", "pending", "missing_data",
        )},
        "by_direction": {
            side: _performance([r for r in rows if r["direction"] == side])
            for side in ("long", "short")
        },
    }


def build_trade_report(bars: Sequence[DailyBar], signals: Iterable[tuple[date, str]]) -> dict:
    """고정 마감 봉과 유효 신호(실제 발행일, 방향)로 전체 신호 처리 내역을 만든다."""
    if not bars or any(a.day >= b.day for a, b in zip(bars, bars[1:])):
        raise ValueError("마감 일봉을 중복 없이 날짜 오름차순으로 입력하세요")
    by_day = {b.day: b for b in bars}
    by_signal_day = defaultdict(list)
    for day, direction in signals:
        if day not in by_day or direction not in ("long", "short"):
            raise ValueError("신호의 실제 발행일과 방향을 확인하세요")
        by_signal_day[day].append(direction)

    split_index = len(bars) * EARLY_PCT // 100
    split = bars[split_index].day
    occupied_through = date.min
    rows = []
    for day, directions in sorted(by_signal_day.items()):
        segment = "early" if day < split else "late"
        conflict = len(set(directions)) > 1
        for direction in directions:
            row = {
                "segment": segment, "signal_day": day.isoformat(), "direction": direction,
                "entry_day": None, "exit_day": None, "reason": None,
                "gross_return_pct": None, "net_return_pct": None,
            }
            if segment == "early" and day + MAX_BARS * DAY >= split:
                row["status"] = "excluded_boundary"
            elif conflict:
                row["status"] = "skipped_conflict"
            elif day < occupied_through:
                row["status"] = "skipped_overlap"
            else:
                occupied_through = _simulate(row, day, by_day, bars[-1].day)
            rows.append(row)

    return {
        "method_version": METHOD_VERSION,
        "policy": {
            "entry": "next_day_open", "stop_pct": STOP_PCT, "target_pct": TARGET_PCT,
            "max_bars": MAX_BARS, "fee_pct_per_side": FEE_PCT_PER_SIDE,
            "slippage_pct_per_side": SLIPPAGE_PCT_PER_SIDE, "early_sample_pct": EARLY_PCT,
            "gap_fill": "open", "same_bar_hits": "stop_first",
            "positions": "single_across_directions", "same_day_conflict": "skip_both",
            "funding_modeled": False, "leveraged": False,
        },
        "split_day": split.isoformat(),
        "segments": [
            _summary("all", bars, rows),
            _summary("early", bars[:split_index], [r for r in rows if r["segment"] == "early"]),
            _summary("late", bars[split_index:], [r for r in rows if r["segment"] == "late"]),
        ],
        "trades": rows,
    }


def get_trade_report() -> dict:
    from app.services.candle_validation import load_fixed_sample

    sample = load_fixed_sample()
    return build_trade_report(sample.bars, ((s.day, s.direction) for s in sample.signals))
