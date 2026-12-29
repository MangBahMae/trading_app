"""
일봉 패널 신호 모으기: 선/존 목록을 주면 날마다의 신호(위험 단계 적용 뒤)를 돌려준다.

응답의 signals는 지금 있는 선/존 전부로, 롱 진행선(long_runs.py)의 개수는 그날까지 그은 선/존만으로 구한다. 둘이 어긋나지 않게
같은 PanelSignals.days()를 쓴다. 시세와 선/존에 상관없는 신호는 만들 때 한 번만, 선/존 신호는 도형 하나마다 한 번만 계산하고
days()는 합치기만 하므로 선/존 조합을 여러 번 바꿔 불러도 느려지지 않는다.
"""
import pandas as pd

import bullish_engulfing
import candle_patterns
import crash_retest
import feature_flags
import floor_candle
import high_retest
import manual_lines
import pipeline
import selling_climax
import trend_risk
import zone_signals


class PanelSignals:
    def __init__(self, df: pd.DataFrame, auto_signals: dict, lines: list[dict]):
        """df, auto_signals: pipeline.load_dashboard_data()의 결과. lines: 쓸 수 있는 선/존 전부(lines_store.list_lines())."""
        self._size = len(df)
        climax = selling_climax.compute_selling_climax_signals(df)
        signals = selling_climax.prefer_climax(pipeline.panel_signals_by_date(df, auto_signals), climax)
        signals = trend_risk.drop_trend_signals(signals)   # 추세는 신호가 아니라 날짜별 값(trend_by_date)으로 내려준다
        self.crash_retests = crash_retest.find_crash_retests(df)
        self.high_retests = high_retest.find_high_retests(df)
        # 선/존은 near_zone 표시에만 쓰인다(신호의 개수나 방향은 안 바뀐다)
        candles = candle_patterns.compute_candle_streak_signals(df, zones=lines)
        floor_candles = floor_candle.compute_floor_candle_signals(df, candles) if feature_flags.ENABLE_FLOOR_CANDLE else {}
        # 선 신호는 이 둘 사이에, 존 신호는 맨 뒤에 붙는다
        self._before_lines = (
            (signals, trend_risk.OTHER),
            (climax, trend_risk.CLIMAX),
            (crash_retest.retest_signals(df, self.crash_retests), trend_risk.OTHER),
            (high_retest.retest_signals(df, self.high_retests), trend_risk.OTHER),
            (bullish_engulfing.compute_bullish_engulfing_signals(df), trend_risk.ENGULFING),
        )
        self._after_lines = (
            (candles, trend_risk.CANDLE),
            (floor_candles, trend_risk.CANDLE),   # 방향이 reference라 위험 단계는 붙지 않는다
        )
        self._market = trend_risk.market_conditions(df)
        self._by_line = {
            line["id"]: (
                manual_lines.compute_line_side_signals(df, [line]),
                zone_signals.compute_zone_side_signals(df, [line]),
                trend_risk.line_breaks(df, line),
            )
            for line in lines
        }

    def days(self, lines: list[dict]) -> tuple[list[list[tuple]], dict]:
        """이 선/존만 있을 때의 (날마다의 [(Signal, 방향 또는 None), ...], 위험 단계). lines는 만들 때 준 것 중 일부."""
        parts = [self._by_line[line["id"]] for line in lines]
        risk = trend_risk.combine_risk(self._market, [breaks for _lines, _zones, breaks in parts])
        groups = (
            *self._before_lines,
            *((line_signals, trend_risk.OTHER) for line_signals, _zones, _breaks in parts),
            *self._after_lines,
            *((zones, trend_risk.OTHER) for _lines, zones, _breaks in parts),
        )
        days = []
        for i in range(self._size):
            day_risk = {side: risk[side][i] for side in risk}
            days.append([
                item for group, kind in groups if group.get(i)
                for item in trend_risk.apply_risk(group[i], day_risk, kind)
            ])
        return days, risk

    def counts(self, lines: list[dict]) -> tuple[list[int], list[int]]:
        """이 선/존만 있을 때 패널 버튼의 (롱 수, 숏 수), 행별 목록. 참고(reference)는 세지 않는다."""
        days, _risk = self.days(lines)
        return tuple([sum(s.direction == side for s, _side in day) for day in days] for side in ("long", "short"))
