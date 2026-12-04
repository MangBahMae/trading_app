"""마감 일봉 신호 이후의 가격 관찰. 매매 시뮬레이터/승률 계산기가 아니다.

입력 signal_day는 패턴의 중심일이 아니라 실제 신호가 알려진 UTC 봉 날짜다.
OHLC 공급자는 실제 마감 시세와 기존 신호 엔진의 발행일을 전달해야 한다.
이 모듈은 신호를 생성/수정하거나 DB에 접근하지 않는다.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from numbers import Real
from typing import Sequence

METHOD_VERSION = "daily-signal-outcomes-v1"


def _number(value: float, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError(f"{name}: 유한한 숫자가 필요합니다")


@dataclass(frozen=True)
class DailyBar:
    day: date  # UTC 기준 봉 시작 날짜
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self) -> None:
        if type(self.day) is not date:
            raise ValueError("day: UTC 날짜(date)가 필요합니다")
        for name in ("open", "high", "low", "close"):
            value = getattr(self, name)
            _number(value, name)
            if value <= 0:
                raise ValueError(f"{name}: 양수 가격이 필요합니다")
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("OHLC 가격 순서가 올바르지 않습니다")


@dataclass(frozen=True)
class OutcomePolicy:
    # % 단위. 예: 1.0은 ±1%. 최적값을 가정하지 않고 호출자가 사전 지정한다.
    neutral_band_pct: float
    horizons: tuple[int, ...] = (1, 3, 5, 10)

    def __post_init__(self) -> None:
        _number(self.neutral_band_pct, "neutral_band_pct")
        if not 0 <= self.neutral_band_pct < 100:
            raise ValueError("중립 구간은 0 이상 100 미만의 %여야 합니다")
        if not isinstance(self.horizons, tuple) or not self.horizons:
            raise ValueError("horizons: 비어 있지 않은 튜플이 필요합니다")
        if any(type(h) is not int or h <= 0 for h in self.horizons):
            raise ValueError("관찰 기간은 양의 정수여야 합니다")
        if tuple(sorted(set(self.horizons))) != self.horizons:
            raise ValueError("관찰 기간은 중복 없이 오름차순이어야 합니다")


def _close_time(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), datetime.min.time(), timezone.utc)


def measure_daily_signal(
    bars: Sequence[DailyBar],
    *,
    signal_day: date,
    direction: str,
    as_of: datetime,
    policy: OutcomePolicy,
) -> dict:
    """신호 뒤 1/3/5/10개 UTC 일봉의 종가와 경로를 관찰한다.

    - 신호봉 자체의 고가/저가는 이후 경로에 포함하지 않는다.
    - 신호봉 종가 기준과 다음 봉 시가 기준 변화를 따로 반환한다.
    - 미마감 기간은 pending, 마감됐어야 할 봉 누락은 missing_data다.
    - 중립 종가와 구간 전체 횡보를 구분한다. 매매 승/패는 판정하지 않는다.
    - 수수료/슬리피지/펀딩/체결/포지션은 모델링하지 않는다.
    """
    if type(signal_day) is not date:
        raise ValueError("signal_day: 실제 신호 발행 봉의 UTC 날짜가 필요합니다")
    if direction not in ("long", "short"):
        raise ValueError("direction은 long 또는 short여야 합니다")
    if not isinstance(as_of, datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of: 시간대가 지정된 기준시각이 필요합니다")
    if not isinstance(policy, OutcomePolicy):
        raise ValueError("OutcomePolicy가 필요합니다")
    now = as_of.astimezone(timezone.utc)
    series = tuple(bars)
    if any(not isinstance(bar, DailyBar) for bar in series):
        raise ValueError("bars에는 DailyBar만 허용됩니다")
    if any(a.day >= b.day for a, b in zip(series, series[1:])):
        raise ValueError("봉 날짜는 중복 없이 오름차순이어야 합니다")
    by_day = {bar.day: bar for bar in series}
    signal_bar = by_day.get(signal_day)
    if signal_bar is None or _close_time(signal_day) > now:
        raise ValueError("마감된 신호봉이 필요합니다")
    outcomes = []
    for horizon in policy.horizons:
        days = [signal_day + timedelta(days=i) for i in range(1, horizon + 1)]
        missing = [d.isoformat() for d in days if _close_time(d) <= now and d not in by_day]
        available = sum(_close_time(d) <= now and d in by_day for d in days)
        observed_at = _close_time(days[-1])
        row = {
            "horizon_bars": horizon,
            "period_end_day": days[-1].isoformat(),
            "period_closes_at_utc": observed_at.isoformat(),
            "available_closed_bars": available,
            "missing_closed_days": missing,
            "status": "missing_data" if missing else ("pending" if observed_at > now else "complete"),
            "metrics": None,
        }
        if row["status"] == "complete":
            future = [by_day[d] for d in days]
            anchor = future[0].open
            end = future[-1].close
            peak = max(b.high for b in future)
            trough = min(b.low for b in future)
            up = max(0.0, (peak / anchor - 1.0) * 100.0)
            down = max(0.0, (1.0 - trough / anchor) * 100.0)
            lower = anchor * (1 - policy.neutral_band_pct / 100.0)
            upper = anchor * (1 + policy.neutral_band_pct / 100.0)
            move = "up" if end > upper else ("down" if end < lower else "neutral_endpoint")
            match = "neutral_endpoint" if move == "neutral_endpoint" else (
                "favorable_endpoint" if (move == "up") == (direction == "long") else "adverse_endpoint"
            )
            row["metrics"] = {
                "next_open": anchor,
                "end_close": end,
                "signal_close_to_end_pct": (end / signal_bar.close - 1.0) * 100.0,
                "next_open_to_end_pct": (end / anchor - 1.0) * 100.0,
                "max_up_from_next_open_pct": up,
                "max_down_from_next_open_pct": down,
                "max_favorable_pct": up if direction == "long" else down,
                "max_adverse_pct": down if direction == "long" else up,
                "endpoint_move": move,
                "directional_endpoint": match,
                "whole_path_inside_band": trough >= lower and peak <= upper,
                "first_peak_bar": next(i for i, b in enumerate(future, 1) if b.high == peak),
                "first_trough_bar": next(i for i, b in enumerate(future, 1) if b.low == trough),
            }
        outcomes.append(row)
    return {
        "method_version": METHOD_VERSION,
        "signal_day": signal_day.isoformat(),
        "signal_available_at_utc": _close_time(signal_day).isoformat(),
        "direction": direction,
        "neutral_band_pct": policy.neutral_band_pct,
        "evaluation_kind": "price_observation_not_trading_performance",
        "outcomes": outcomes,
    }
