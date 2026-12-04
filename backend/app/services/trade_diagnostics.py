"""고정 체결 경로의 비용 민감도·실현 손익 진단. 실계좌 성과가 아니다."""
from datetime import date
from math import isfinite
from statistics import fmean

VERSION = "fixed-quote-diagnostics-v1"
COST_MULTIPLIERS = (0.0, 1.0, 2.0)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("유한한 숫자가 필요합니다")
    return value


def _metrics(net):
    wins = [x for x in net if x > 0]
    losses = [x for x in net if x < 0]
    total = peak = drawdown = 0.0
    streak = max_streak = 0
    for x in net:
        total += x
        peak = max(peak, total)
        drawdown = max(drawdown, peak - total)
        streak = streak + 1 if x < 0 else 0
        max_streak = max(max_streak, streak)
    n = len(net)
    return dict(closed=n, wins=len(wins), losses=len(losses), breakeven=n-len(wins)-len(losses),
                win_rate_pct=100*len(wins)/n if n else None,
                mean_net_pct=fmean(net) if n else None,
                mean_win_pct=fmean(wins) if wins else None,
                mean_loss_pct=fmean(losses) if losses else None,
                profit_factor=sum(wins)/-sum(losses) if losses else None,
                profit_factor_status="defined" if losses else ("no_losses" if wins else "no_nonzero_trades"),
                realized_drawdown_points=drawdown if n else None,
                cumulative_net_points=total if n else None,
                max_consecutive_losses=max_streak if n else None)


def _net(row, fee_pct, slip_pct):
    entry = _number(row["entry_open"])
    exit_quote = _number(row["exit_quote"])
    if entry <= 0 or exit_quote <= 0 or row["direction"] not in ("long", "short"):
        raise ValueError("체결 가격과 방향을 확인하세요")
    sign = 1 if row["direction"] == "long" else -1
    buy_sell = sign * slip_pct / 100
    a, b = entry * (1 + buy_sell), exit_quote * (1 - buy_sell)
    return 100 * (sign * (b-a) - (a+b)*fee_pct/100) / entry


def build_diagnostics(report):
    """PR #19의 fixed-daily-trades-v1 보고서 계약을 소비한다. 입력은 변경하지 않는다.

    고정 진입 명목(매 거래 100 기준)의 실현 수익률 합을 점수로 사용한다.
    장중 평가손익·복리·펀딩·강제청산은 포함하지 않는다. 비용만 바꾸며 체결 경로는 고정한다.
    """
    if report["method_version"] != "fixed-daily-trades-v1":
        raise ValueError("지원하지 않는 모의 체결 버전")
    policy = report["policy"]
    fee = _number(policy["fee_pct_per_side"])
    slip = _number(policy["slippage_pct_per_side"])
    if not 0 <= fee < 50 or not 0 <= slip < 50:
        raise ValueError("비용 민감도 범위를 확인하세요")
    closed = [r for r in report["trades"] if r["status"] == "closed"]
    closed.sort(key=lambda r: (date.fromisoformat(r["exit_day"]), date.fromisoformat(r["entry_day"])))
    previous_exit = None
    for row in closed:
        entry_day = date.fromisoformat(row["entry_day"])
        exit_day = date.fromisoformat(row["exit_day"])
        if (exit_day < entry_day or (previous_exit is not None and entry_day <= previous_exit)
                or row["segment"] not in ("early", "late")):
            raise ValueError("단일 포지션의 청산 순서 또는 구간 오류")
        previous_exit = exit_day
        if abs(_net(row, fee, slip) - _number(row["net_return_pct"])) > 1e-8:
            raise ValueError("기준 비용 손익 재계산 불일치")
    segments = []
    for segment in ("all", "early", "late"):
        selected = [r for r in closed if segment == "all" or r["segment"] == segment]
        scenarios = []
        for multiplier in COST_MULTIPLIERS:
            f, s = fee*multiplier, slip*multiplier
            net = [_net(r, f, s) for r in selected]
            scenarios.append(dict(cost_multiplier=multiplier, fee_pct_per_side=f,
                                  slippage_pct_per_side=s, **_metrics(net)))
        segments.append(dict(id=segment, scenarios=scenarios))
    return dict(method_version=VERSION, source_method=report["method_version"],
                excluded_nonclosed=len(report["trades"])-len(closed), segments=segments,
                drawdown_basis="fixed_notional_closed_only_points_not_account_pct",
                cost_basis="fixed_entry_exit_quotes_no_path_reoptimization",
                evidence="exploratory_simulation_not_live_performance")
