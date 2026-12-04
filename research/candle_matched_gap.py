"""PR #19의 고정 표본 보고서와 비교군 차이 분석을 연결하는 읽기 전용 CLI.

#19 코드가 함께 있는 작업 사본의 루트에서 PYTHONPATH=backend python
research/candle_matched_gap.py > /tmp/candle_matched_gap.json 으로 재현한다.
"""
import json
from collections import defaultdict
from math import isclose

from app.services.matched_gap import MatchedDay, matched_gap


def build_report(validation):
    sample = validation.load_fixed_sample()
    original = validation.get_observation_report()
    bars = sample.bars
    by_index = defaultdict(set)
    for event in sample.signals:
        by_index[event.index].add(event.direction)
    results = []
    for direction in ("long", "short"):
        favorable = "up" if direction == "long" else "down"
        for horizon in validation.POLICY.horizons:
            rows = []
            for i, bar in enumerate(bars):
                if i + horizon >= len(bars):
                    continue  # 연속 마감 표본의 미확정 결과는 제외
                sides = by_index[i]
                if sides and direction not in sides:
                    continue  # 반대 방향 신호일도 무신호 비교군이 아니다
                trend, volatility, _ = validation._context(bars, i)
                hit = validation._move(bar.close, bars[i + horizon].close) == favorable
                rows.append(MatchedDay(bar.day, trend, volatility, direction in sides, hit))
            result = matched_gap(rows, bars[0].day, bars[-1].day)
            # 기존 화면 집계와 동일 모집단·층별 가중치인지 확인한 뒤에만 출력한다.
            reference = next(r for r in original["rows"] if r["direction"] == direction and r["horizon"] == horizon)
            estimate = result["estimate"]
            if (result["total_signal_n"] != reference["complete"]
                    or result["total_control_n"] != reference["control_n"]):
                raise ValueError("기존 검증과 확정 모집단 불일치")
            if estimate is None:
                if reference["matched_signal_n"] != 0:
                    raise ValueError("기존 검증과 비교 가능한 층 불일치")
            elif (estimate["signal_n"] != reference["matched_signal_n"]
                    or estimate["control_n"] != reference["matched_n"]
                    or not isclose(estimate["signal_hit_pct"], reference["matched_signal_hit_pct"], abs_tol=1e-9)
                    or not isclose(estimate["control_hit_pct"], reference["matched_hit_pct"], abs_tol=1e-9)):
                raise ValueError("기존 검증과 조건 비교군 집계 불일치")
            results.append(dict(direction=direction, horizon=horizon, **result))
    return dict(dataset=original["dataset"], source_policy=original["policy"],
                evidence="exploratory_development_sample_not_causal_or_out_of_sample", rows=results)


if __name__ == "__main__":
    from app.services import candle_validation

    print(json.dumps(build_report(candle_validation), ensure_ascii=False, indent=2, allow_nan=False))
